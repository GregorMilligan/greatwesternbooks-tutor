"""POST /api/chat: passes one message to the Foundry agent and returns its reply.

The browser never sees any Azure credentials. This function signs in to Foundry
with the app registration whose details are stored as environment variables
in the Static Web App (AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET).

Request:  {"message": "...", "conversation_id": "..." or null, "mode": "guide" or "answer"}
Response: {"reply": "...", "sources": ["Plato - Dialogues - part 2 of 3", ...], "conversation_id": "..."}
"""
import json
import logging
import os
import re
import time
from collections import defaultdict, deque

import azure.functions as func

ENDPOINT = os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "")
AGENT_NAME = os.environ.get("FOUNDRY_AGENT_NAME", "")
MAX_MESSAGE_CHARS = 1500
MAX_PER_MINUTE = int(os.environ.get("MAX_MESSAGES_PER_MINUTE", "6"))     # per visitor
MAX_PER_DAY = int(os.environ.get("MAX_MESSAGES_PER_DAY", "60"))         # per visitor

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


def _too_many(visitor):
    now = time.time()
    q = _recent[visitor]
    while q and now - q[0] > 86400:
        q.popleft()
    if len(q) >= MAX_PER_DAY or sum(1 for t in q if now - t < 60) >= MAX_PER_MINUTE:
        return True
    q.append(now)
    return False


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

    visitor = (req.headers.get("x-forwarded-for") or "unknown").split(",")[0].strip()
    if _too_many(visitor):
        return _reply(429, {"error": "You've asked a lot of questions in a short time. Please wait a minute and try again."})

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
