"""POST /api/chat: passes one message to the Foundry agent and returns its reply.

The browser never sees any Azure credentials. This function signs in to Foundry
with the app registration whose details are stored as environment variables
in the Static Web App (AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET).

Request:  {"message": "...", "conversation_id": "..." or null, "mode": "guide" or "answer"}
Response: {"reply": "...", "sources": ["Plato - Dialogues - part 2 of 3", ...], "conversation_id": "..."}
"""
import hashlib
import hmac
import json
import logging
import os
import random
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

import azure.functions as func

ENDPOINT = os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "")
AGENT_NAME = os.environ.get("FOUNDRY_AGENT_NAME", "")
MAX_MESSAGE_CHARS = 1500
MAX_PER_MINUTE = int(os.environ.get("MAX_MESSAGES_PER_MINUTE", "6"))     # per visitor, quick burst check
MAX_PER_HOUR = int(os.environ.get("MAX_MESSAGES_PER_HOUR", "20"))       # per visitor
MAX_PER_DAY = int(os.environ.get("MAX_MESSAGES_PER_DAY", "60"))         # per visitor
# Connection string of a storage account. With it, the hourly and daily counts are kept in
# Table Storage, so they hold across server instances and restarts. Without it, they are kept
# in memory, which is enough for testing but resets whenever Azure restarts the API.
LIMIT_STORE = os.environ.get("RATE_LIMIT_STORAGE", "")
LIMIT_TABLE = "visitorlimits"

# "Guide me" mode: the tutor teaches by asking rather than telling. The note travels with
# each message, so a visitor can switch modes in the middle of a conversation.
GUIDE_NOTE = (
    "[Tutor mode: GUIDE. Do not give me the answer, and do not summarise the author's position for me. "
    "Instead: (1) ask me two or three short questions that help me think it through myself; "
    "(2) point me to one to three specific passages to read, naming the work and the book, chapter or section, "
    "and quote at most one short line; "
    "(3) if my message is my own attempt at an answer, say briefly what holds up and what the text complicates, "
    "then ask a follow-up question. Keep it under 160 words. Search the texts as usual.]\n\n"
)
ANSWER_NOTE = "[Tutor mode: ANSWER. Answer my question directly, grounded in the texts, citing the works.]\n\n"

_client = None
_table = None
_recent = defaultdict(deque)   # visitor -> times of recent messages (per server instance)


def _openai():
    """Created once per server instance, then reused."""
    global _client
    if _client is None:
        from azure.identity import DefaultAzureCredential
        from azure.ai.projects import AIProjectClient
        project = AIProjectClient(endpoint=ENDPOINT, credential=DefaultAzureCredential())
        _client = project.get_openai_client(agent_name=AGENT_NAME)
    return _client


def _reply(status, body):
    return func.HttpResponse(json.dumps(body), status_code=status, mimetype="application/json")


def _visitor(req):
    """A private key for the visitor's address. Raw IP addresses are never stored.

    IPv6 users are grouped by their /64 network, because one home connection can
    hand out many addresses within it."""
    ip = (req.headers.get("x-forwarded-for") or "unknown").split(",")[0].strip()
    if ip.startswith("["):                       # [IPv6]:port
        ip = ip[1:].split("]")[0]
    elif ip.count(":") == 1:                     # IPv4:port
        ip = ip.split(":")[0]
    if ":" in ip:
        ip = ":".join((ip.split(":") + ["0"] * 4)[:4]) + "::/64"
    key = (LIMIT_STORE or os.environ.get("AZURE_CLIENT_SECRET", "") or "local").encode()
    return hmac.new(key, ip.encode(), hashlib.sha256).hexdigest()[:32]


def _burst(visitor):
    """True if this visitor sent too many messages in the last minute (kept in memory)."""
    now = time.time()
    q = _recent[visitor]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= MAX_PER_MINUTE:
        return True
    q.append(now)
    return False


_memory_counts = {}   # (visitor, window) -> count, used when no storage account is set


def _store():
    global _table
    if _table is None:
        from azure.data.tables import TableServiceClient
        _table = TableServiceClient.from_connection_string(LIMIT_STORE).create_table_if_not_exists(LIMIT_TABLE)
    return _table


def _count(visitor, window):
    """Add one to the visitor's count for this window (an hour or a day) and return the new count."""
    if not LIMIT_STORE:
        if len(_memory_counts) > 50000:
            _memory_counts.clear()
        n = _memory_counts[(visitor, window)] = _memory_counts.get((visitor, window), 0) + 1
        return n
    from azure.core import MatchConditions
    from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
    table = _store()
    for _ in range(10):   # two messages at the same moment: the one that lost tries again
        try:
            row = table.get_entity(visitor, window)
        except ResourceNotFoundError:
            try:
                table.create_entity({"PartitionKey": visitor, "RowKey": window, "n": 1})
                return 1
            except ResourceExistsError:
                continue
        row["n"] = int(row.get("n", 0)) + 1
        try:
            table.update_entity(row, etag=row.metadata["etag"], match_condition=MatchConditions.IfNotModified)
            return row["n"]
        except ResourceModifiedError:
            time.sleep(random.uniform(0.02, 0.2))
    raise RuntimeError("Could not update the usage count")


def _limit_message(visitor):
    """None if the visitor may ask, otherwise a friendly message saying when they can ask again."""
    if _burst(visitor):
        return "You're asking questions very quickly. Please wait a minute, then try again."
    now = datetime.now(timezone.utc)
    try:
        if _count(visitor, "h" + now.strftime("%Y%m%d%H")) > MAX_PER_HOUR:
            minutes = 60 - now.minute
            wait = "a minute" if minutes <= 1 else f"{minutes} minutes"
            return (f"You've reached the limit of {MAX_PER_HOUR} questions an hour. "
                    f"You can ask again in {wait}. In the meantime, try reading the passages the tutor suggested.")
        if _count(visitor, "d" + now.strftime("%Y%m%d")) > MAX_PER_DAY:
            return (f"You've reached the limit of {MAX_PER_DAY} questions a day. "
                    "Please come back tomorrow. Thanks for reading with the tutor!")
    except Exception:   # never turn visitors away because the counter is unavailable
        logging.exception("Usage limit check failed")
    return None


def _sources(response):
    """File names the agent cited, in order, without repeats."""
    names = []
    for item in getattr(response, "output", None) or []:
        for part in getattr(item, "content", None) or []:
            for ann in getattr(part, "annotations", None) or []:
                name = getattr(ann, "filename", None) or getattr(ann, "file_id", None)
                if name:
                    name = re.sub(r"\.md$", "", name)
                    if name not in names:
                        names.append(name)
    return names


def main(req: func.HttpRequest) -> func.HttpResponse:
    if not ENDPOINT or not AGENT_NAME:
        return _reply(500, {"error": "The site isn't set up yet: FOUNDRY_PROJECT_ENDPOINT and FOUNDRY_AGENT_NAME are missing."})
    try:
        data = req.get_json()
    except ValueError:
        return _reply(400, {"error": "Send JSON with a 'message'."})

    message = str(data.get("message") or "").strip()
    conversation_id = data.get("conversation_id") or None
    mode = "answer" if data.get("mode") == "answer" else "guide"
    if not message:
        return _reply(400, {"error": "Please type a question."})
    if len(message) > MAX_MESSAGE_CHARS:
        return _reply(400, {"error": f"Please keep questions under {MAX_MESSAGE_CHARS} characters."})

    limited = _limit_message(_visitor(req))
    if limited:
        return _reply(429, {"error": limited})

    try:
        client = _openai()
        if not conversation_id:
            conversation_id = client.conversations.create().id
        response = client.responses.create(
            conversation=conversation_id, input=(GUIDE_NOTE if mode == "guide" else ANSWER_NOTE) + message)
    except Exception as e:   # keep Azure details out of the visitor's view
        logging.exception("Agent call failed")
        text = str(e).lower()
        if "rate limit" in text or "429" in text or "too_many_requests" in text:
            return _reply(503, {"error": "The tutor is busy right now. Please try again in a minute."})
        return _reply(502, {"error": "Sorry, the tutor couldn't answer just now. Please try again."})

    reply = re.sub(r"\s*【[^】]*】", "", response.output_text or "").strip()
    return _reply(200, {"reply": reply, "sources": _sources(response), "conversation_id": conversation_id})
