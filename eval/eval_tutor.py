"""Test the live tutor against the gold question set, and write a short report.

Three steps, each one command. Each step saves its output, so you can stop and resume.

  1. ask     send the gold questions to the tutor (Answer and Guide me modes) and save the replies
  2. score   check every reply: retrieval, quotes, faithfulness, abstention, Guide me behaviour
  3. report  write report.md for the run, compared with the previous run if there is one

Typical use, from the repo folder on a computer signed in to Azure (`az login`):

  pip install azure-ai-projects azure-identity
  export FOUNDRY_PROJECT_ENDPOINT="https://<resource>.services.ai.azure.com/api/projects/<project>"
  export FOUNDRY_AGENT_NAME="<agent name>"
  export GB_CORPUS=~/Desktop/Westernbooks_project/corpus_v2      # holds chunks.jsonl and works.csv
  python3 eval/eval_tutor.py ask    --run 2026-12-01
  python3 eval/eval_tutor.py score  --run 2026-12-01
  python3 eval/eval_tutor.py report --run 2026-12-01

How questions reach the tutor (--via):
  foundry  (default) talks to the Foundry agent directly, with your own Azure sign-in. It sends the
           same Answer/Guide notes as the website (read from api/chat/__init__.py), so the agent sees
           exactly what a visitor's message looks like. It also records which passages file search
           returned, which the passage-level retrieval score needs. The visitor limits don't apply.
  site     posts to the website's /api/chat like a visitor would. It waits between questions to stay
           under the 20-an-hour limit (100 questions take about two days), and stops politely at the
           daily limit; run the same command again to carry on. No passage-level retrieval score.

Cost (gpt-5-mini, 50 questions x 2 modes): about $1 for the answers and $0.50 for the judge.
Use --limit, --qids or --modes for a smaller run, and score --no-judge for the free checks only.

Only `ask --via foundry` and the judge need the Azure packages. Everything else is standard library.
"""
import argparse
import ast
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
GOLD = os.path.join(HERE, 'gold_eval_v1.jsonl')
RUNS = os.path.join(HERE, 'runs')
API_FILE = os.path.join(REPO, 'api', 'chat', '__init__.py')
MODES = ('answer', 'guide')

# Works that are not cleared for UK publication, so they are not in the public tutor's files
# (same list as ingestion_code/export_for_agent.py). Gold questions about them should get a
# "that book isn't in this collection" reply, so they are scored with the abstention questions.
NOT_IN_PUBLIC = {
    'aeschylus__agamemnon__gilbert-murray',
    'aeschylus__the-eumenides__gilbert-murray',
    'aeschylus__the-libation-bearers__gilbert-murray',
    'bertrand-russell__the-problems-of-philosophy',
    'jean-jacques-rousseau__the-social-contract__g-d-h-cole',
    'r-h-tawney__the-acquisitive-society',
    't-s-eliot__poetry',
    'thomas-mann__short-fiction__various-translators',
}

# ----------------------------------------------------------------------------------------- utils

def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def append_jsonl(path, row):
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')


def load_gold(args):
    gold = [q for q in read_jsonl(GOLD) if q.get('status') != 'rejected']
    if getattr(args, 'qids', None):
        want = set(args.qids.split(','))
        gold = [q for q in gold if q['qid'] in want]
    return gold


def expected(q):
    """What the tutor should do: 'answer', or 'abstain' (outside the corpus, or not in the public files)."""
    if not q.get('answerable', True):
        return 'abstain'
    if any(w in NOT_IN_PUBLIC for w in q.get('work_ids', [])):
        return 'abstain'
    return 'answer'


def run_dir(name):
    d = os.path.join(RUNS, name)
    os.makedirs(d, exist_ok=True)
    return d


WORD = re.compile(r"[a-z0-9]+")


def words(s):
    """Lower-case word tokens, ignoring punctuation, curly quotes, dashes and accents on common letters."""
    s = (s or '').replace('﻿', '').replace('⁠', '').lower()
    s = s.replace('’', "'").replace("'", '')            # don't -> dont, so contractions match
    for a, b in (('é', 'e'), ('è', 'e'), ('ê', 'e'), ('à', 'a'), ('â', 'a'), ('ô', 'o'),
                 ('ö', 'o'), ('ü', 'u'), ('ï', 'i'), ('ç', 'c'), ('æ', 'ae'), ('œ', 'oe')):
        s = s.replace(a, b)
    return WORD.findall(s)


def safe_name(s, n=80):
    """The file-name rule used by export_for_agent.py, so cited file names map back to works."""
    s = re.sub(r'[\\/:*?"<>|]+', '', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s[:n].rstrip()

# ---------------------------------------------------------------------------------------- corpus

class Corpus:
    """Primary-text chunks, grouped by work, with a quick way to find where a quote comes from."""

    def __init__(self, folder):
        chunks_path = os.path.join(folder, 'chunks.jsonl')
        works_path = os.path.join(folder, 'works.csv')
        for p in (chunks_path, works_path):
            if not os.path.exists(p):
                sys.exit(f'Not found: {p}\nSet GB_CORPUS (or --corpus) to the corpus_v2 folder.')
        self.works = {r['work_id']: r for r in csv.DictReader(open(works_path, encoding='utf-8'))}
        self.chunks = {}                       # chunk_id -> chunk
        self.by_work = defaultdict(list)       # work_id -> [chunk_id, ...] in order
        self.text = {}                         # work_id -> ' '.join(words) of the whole work
        self.offsets = defaultdict(list)       # work_id -> [(start offset in text, chunk_id), ...]
        parts = defaultdict(list)
        with open(chunks_path, encoding='utf-8') as f:
            for line in f:
                c = json.loads(line)
                if c.get('role') != 'primary':
                    continue
                cid, wid = c['chunk_id'], c['work_id']
                c['words'] = words(c['text'])
                self.chunks[cid] = c
                self.by_work[wid].append(cid)
                parts[wid].append(c['words'])
        for wid, lists in parts.items():
            pos, buf = 0, []
            for cid, ws in zip(self.by_work[wid], lists):
                self.offsets[wid].append((pos, cid))
                s = ' '.join(ws)
                buf.append(s)
                pos += len(s) + 1
            self.text[wid] = ' '.join(buf)
        self.file_to_work = self._file_names()

    def _file_names(self):
        """Map each exported file's name (without 'part i of n') to its work_id."""
        out = {}
        for wid, w in self.works.items():
            title = (w.get('title') or wid).replace('﻿', '').strip()
            authors = (w.get('authors') or '').replace('﻿', '').strip().replace(';', ',')
            out[f'{safe_name(authors, 60)} - {safe_name(title)}'.lower()] = wid
        return out

    def work_of_file(self, name):
        base = re.sub(r'\.md$', '', name or '').strip()
        base = re.sub(r' - part \d+ of \d+$', '', base).lower()
        return self.file_to_work.get(base)

    def label(self, wid):
        w = self.works.get(wid, {})
        a = (w.get('authors') or '').split(';')[0].strip()
        return f"{a}, {w.get('title', wid)}" if a else w.get('title', wid)

    def chunk_at(self, wid, offset):
        lo, hi, best = 0, len(self.offsets[wid]) - 1, None
        while lo <= hi:
            mid = (lo + hi) // 2
            if self.offsets[wid][mid][0] <= offset:
                best, lo = self.offsets[wid][mid][1], mid + 1
            else:
                hi = mid - 1
        return best

    def find(self, quote_words, prefer=()):
        """Where a quote appears, verbatim (ignoring punctuation and case).

        Returns (work_id, chunk_id) for the first match, looking in the preferred works first,
        or (None, None) if the words appear nowhere in the corpus in that order."""
        needle = ' '.join(quote_words)
        if not needle:
            return None, None
        order = list(dict.fromkeys([w for w in prefer if w in self.text] + list(self.text)))
        for wid in order:
            hay = self.text[wid]
            i = hay.find(needle)
            while i >= 0:
                # only whole-word matches
                if (i == 0 or hay[i - 1] == ' ') and (i + len(needle) == len(hay) or hay[i + len(needle)] == ' '):
                    return wid, self.chunk_at(wid, i)
                i = hay.find(needle, i + 1)
        return None, None

    def near(self, quote_words, works_to_search, n=4):
        """Best partial match for a quote that isn't verbatim: share of its 4-word runs found in one chunk.

        Only searches the given works (the cited and gold ones), which keeps it quick."""
        grams = {tuple(quote_words[i:i + n]) for i in range(len(quote_words) - n + 1)}
        if not grams:
            return 0.0, None
        best, best_id = 0.0, None
        for wid in works_to_search:
            for cid in self.by_work.get(wid, []):
                ws = self.chunks[cid]['words']
                have = {tuple(ws[i:i + n]) for i in range(len(ws) - n + 1)}
                share = len(grams & have) / len(grams)
                if share > best:
                    best, best_id = share, cid
        return best, best_id

# ------------------------------------------------------------------------------------------- ask

def website_notes():
    """GUIDE_NOTE and ANSWER_NOTE exactly as the website's API sends them."""
    tree = ast.parse(open(API_FILE, encoding='utf-8').read())
    notes = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in ('GUIDE_NOTE', 'ANSWER_NOTE'):
                notes[node.targets[0].id] = ast.literal_eval(node.value)
    return {'guide': notes['GUIDE_NOTE'], 'answer': notes['ANSWER_NOTE']}


def clean_reply(text):
    return re.sub(r'\s*【[^】]*】', '', text or '').strip()


class FoundryTutor:
    def __init__(self):
        endpoint = os.environ.get('FOUNDRY_PROJECT_ENDPOINT')
        agent = os.environ.get('FOUNDRY_AGENT_NAME')
        if not endpoint or not agent:
            sys.exit('Set FOUNDRY_PROJECT_ENDPOINT and FOUNDRY_AGENT_NAME (the same values as the website uses).')
        from azure.identity import DefaultAzureCredential
        from azure.ai.projects import AIProjectClient
        project = AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential())
        self.client = project.get_openai_client(agent_name=agent)
        self.notes = website_notes()
        self.include_ok = True

    def ask(self, question, mode):
        conv = self.client.conversations.create().id
        msg = self.notes[mode] + question
        try:
            if self.include_ok:
                try:
                    r = self.client.responses.create(conversation=conv, input=msg,
                                                     include=['file_search_call.results'])
                except Exception as e:
                    if 'include' not in str(e).lower():
                        raise
                    self.include_ok = False
                    print('  (the agent would not return search results; passage retrieval will be blank)')
                    r = self.client.responses.create(conversation=conv, input=msg)
            else:
                r = self.client.responses.create(conversation=conv, input=msg)
        finally:
            try:
                self.client.conversations.delete(conv)
            except Exception:
                pass
        sources, queries = [], []
        searched = [] if self.include_ok else None      # None = not recorded, [] = search returned nothing
        for item in getattr(r, 'output', None) or []:
            if getattr(item, 'type', '') == 'file_search_call':
                queries += list(getattr(item, 'queries', None) or [])
                for res in getattr(item, 'results', None) or []:
                    if searched is not None:
                        searched.append({'filename': getattr(res, 'filename', None),
                                         'score': getattr(res, 'score', None), 'text': getattr(res, 'text', None)})
            for part in getattr(item, 'content', None) or []:
                for ann in getattr(part, 'annotations', None) or []:
                    name = getattr(ann, 'filename', None) or getattr(ann, 'file_id', None)
                    if name:
                        name = re.sub(r'\.md$', '', name)
                        if name not in sources:
                            sources.append(name)
        usage = getattr(r, 'usage', None)
        return {'reply': clean_reply(r.output_text), 'sources': sources, 'searched': searched,
                'search_queries': queries,
                'usage': {'input_tokens': getattr(usage, 'input_tokens', None),
                          'output_tokens': getattr(usage, 'output_tokens', None)} if usage else None}


class SiteTutor:
    def __init__(self, url, gap):
        self.url, self.gap, self.last = url, gap, 0.0

    def ask(self, question, mode):
        wait = self.last + self.gap - time.time()
        if wait > 0:
            print(f'  waiting {wait:.0f}s (visitor limit)')
            time.sleep(wait)
        body = json.dumps({'message': question, 'mode': mode}).encode()
        for attempt in range(3):
            req = urllib.request.Request(self.url, data=body, headers={'Content-Type': 'application/json',
                                                                       'User-Agent': 'gwb-eval/1'})
            self.last = time.time()
            try:
                with urllib.request.urlopen(req, timeout=180) as resp:
                    d = json.loads(resp.read())
                return {'reply': d.get('reply', ''), 'sources': d.get('sources', []), 'searched': None}
            except urllib.error.HTTPError as e:
                msg = ''
                try:
                    msg = json.loads(e.read()).get('error', '')
                except Exception:
                    pass
                if e.code == 429 and 'a day' in msg:
                    raise DailyLimit(msg)
                if e.code == 429 and 'an hour' in msg:
                    m = re.search(r'in (\d+) minutes', msg)
                    secs = (int(m.group(1)) + 1) * 60 if m else 3600
                    print(f'  hourly limit reached, sleeping {secs // 60} minutes')
                    time.sleep(secs)
                    continue
                if e.code in (429, 502, 503):
                    time.sleep(60 * (attempt + 1))
                    continue
                raise
        raise RuntimeError('The site kept refusing the question.')


class DailyLimit(Exception):
    pass


def cmd_ask(args):
    gold = load_gold(args)
    modes = args.modes.split(',')
    out = os.path.join(run_dir(args.run), 'answers.jsonl')
    done = {(r['qid'], r['mode']) for r in read_jsonl(out) if not r.get('error')}
    todo = [(q, m) for q in gold for m in modes if (q['qid'], m) not in done]
    if args.limit:
        todo = todo[:args.limit]
    if not todo:
        print('Nothing to ask: every question already has a reply in this run.')
        return
    print(f'{len(todo)} questions to ask via {args.via} ({len(done)} already done).')
    tutor = FoundryTutor() if args.via == 'foundry' else SiteTutor(args.url, args.gap)
    for i, (q, mode) in enumerate(todo, 1):
        print(f'[{i}/{len(todo)}] {q["qid"]} {mode}: {q["question"][:70]}')
        row = {'qid': q['qid'], 'mode': mode, 'via': args.via, 'asked_at': now(), 'question': q['question']}
        t0 = time.time()
        for attempt in range(4):
            try:
                row.update(tutor.ask(q['question'], mode))
                break
            except DailyLimit as e:
                print(f'Stopped at the daily visitor limit: {e}\nRun the same command tomorrow to carry on.')
                return
            except Exception as e:
                text = str(e).lower()
                if attempt < 3 and ('429' in text or 'rate limit' in text or 'too_many' in text or 'timeout' in text):
                    print(f'  busy, retrying in {30 * (attempt + 1)}s')
                    time.sleep(30 * (attempt + 1))
                    continue
                row['error'] = str(e)[:500]
                print(f'  failed: {row["error"][:200]}')
                break
        row['seconds'] = round(time.time() - t0, 1)
        append_jsonl(out, row)
        if args.via == 'foundry' and args.pause:
            time.sleep(args.pause)
    print(f'Saved to {out}')

# ----------------------------------------------------------------------------------------- score

QUOTE = re.compile(r'"([^"\n]{3,600}?)"|“([^”\n]{3,600}?)”|(?<![A-Za-z])‘([^’\n]{3,600}?)’(?![A-Za-z])|(?<![A-Za-z])\'([^\'\n]{3,600}?)\'(?![A-Za-z])')
PARA = re.compile(r'¶\s*(\d+)(?:\s*[–\-]\s*(\d+))?')
ABSTAIN_HINTS = re.compile(
    r"(isn[’']t|is not|aren[’']t|are not|not) (included|in (the|this) (collection|library|corpus|set))|"
    r"(couldn[’']t|could not|can[’']t|cannot|did not|didn[’']t) find|no passages?|"
    r"(doesn[’']t|does not|don[’']t|do not) (appear|contain|cover|include)|outside (the|this) collection|"
    r"not (part of|among) (the|this)", re.I)
MIN_QUOTE_WORDS = 4


def quotes_in(reply):
    """Quoted passages of four words or more. A quote with an ellipsis is split into its pieces."""
    out = []
    for m in QUOTE.finditer(reply or ''):
        q = next(g for g in m.groups() if g is not None)
        pieces = [p for p in re.split(r'\s*(?:\.\.\.|…|\[\s*\.\.\.\s*\])\s*', q) if p.strip()]
        ws_all = words(q)
        if len(ws_all) < MIN_QUOTE_WORDS:
            continue
        out.append({'quote': q.strip(), 'pieces': [words(p) for p in pieces if len(words(p)) >= 3] or [ws_all]})
    return out


def neighbours(cid, window=1):
    wid, n = cid.rsplit(':', 1)
    width = len(n)
    return {f'{wid}:{int(n) + d:0{width}d}' for d in range(-window, window + 1)}


def gold_ids(q, grade=None):
    return [r['chunk_id'] for r in q.get('relevant', []) if grade is None or r['grade'] >= grade]


def searched_chunks(corpus, searched, gold_works):
    """Which gold chunks appear in the passages file search returned (by shared 8-word runs)."""
    hits = set()
    if not searched:
        return hits
    texts = [words(s.get('text') or '') for s in searched]
    grams = set()
    for ws in texts:
        grams |= {tuple(ws[i:i + 8]) for i in range(len(ws) - 7)}
    for wid in gold_works:
        for cid in corpus.by_work.get(wid, []):
            ws = corpus.chunks[cid]['words']
            g = {tuple(ws[i:i + 8]) for i in range(0, len(ws) - 7, 4)}
            if g and len(g & grams) / len(g) >= 0.3:
                hits.add(cid)
    return hits


def offline_checks(corpus, q, a):
    """Checks that need no model: retrieval, quote verification, cited paragraphs, abstention hints."""
    reply = a.get('reply') or ''
    exp = expected(q)
    gold_works = [w for w in q.get('work_ids', []) if w in corpus.text]
    cited_works = []
    for s in a.get('sources') or []:
        w = corpus.work_of_file(s)
        if w and w not in cited_works:
            cited_works.append(w)
    searched_works = []
    for s in a.get('searched') or []:
        w = corpus.work_of_file(s.get('filename'))
        if w and w not in searched_works:
            searched_works.append(w)

    gold2 = set(gold_ids(q, 2))
    gold_any = set(gold_ids(q))
    gold_near = set().union(*(neighbours(c) for c in gold_any)) if gold_any else set()

    # Quotes: verbatim somewhere in the corpus? In which work and chunk?
    quotes = []
    for item in quotes_in(reply):
        found = [corpus.find(p, prefer=cited_works + gold_works) for p in item['pieces']]
        if all(w for w, _ in found):
            wid, cid = found[0]
            status = 'verbatim'
        else:
            share, cid = corpus.near([w for p in item['pieces'] for w in p], list(dict.fromkeys(cited_works + gold_works)))
            wid = corpus.chunks[cid]['work_id'] if cid else None
            status = 'close' if share >= 0.6 else 'not_found'
        quotes.append({
            'quote': item['quote'], 'status': status, 'work_id': wid, 'chunk_id': cid,
            'in_cited_work': bool(wid and (wid in cited_works or not cited_works)),
            'in_gold_passage': bool(cid and cid in gold_near),
            # echoing the question back in quotation marks is not a citation
            'echoes_question': ' '.join(words(item['quote'])) in ' '.join(words(q['question'])),
        })
    quotes = [x for x in quotes if not x['echoes_question']]

    # Cited paragraph ranges that overlap a gold passage's range (same work, any section label)
    cited_paras = [(int(m.group(1)), int(m.group(2) or m.group(1))) for m in PARA.finditer(reply)]
    para_hit = False
    for cid in gold_any:
        c = corpus.chunks.get(cid)
        if c and any(a0 <= c['para_end'] and b0 >= c['para_start'] for a0, b0 in cited_paras):
            para_hit = True

    hit_searched = searched_chunks(corpus, a.get('searched'), gold_works) if exp == 'answer' else set()
    return {
        'expected': exp,
        'gold_works': gold_works,
        'cited_works': cited_works,
        'searched_works': searched_works,
        'work_cited': (any(w in cited_works for w in gold_works) if exp == 'answer' else None),
        'works_cited_share': (sum(w in cited_works for w in gold_works) / len(gold_works)
                              if exp == 'answer' and gold_works else None),
        'work_searched': (any(w in searched_works for w in gold_works)
                          if exp == 'answer' and a.get('searched') is not None else None),
        'passage_searched': (bool(hit_searched & gold2) if exp == 'answer' and a.get('searched') is not None else None),
        'passage_recall_searched': (len(hit_searched & gold2) / len(gold2)
                                    if exp == 'answer' and gold2 and a.get('searched') is not None else None),
        'passage_used': (para_hit or any(x['in_gold_passage'] for x in quotes)) if exp == 'answer' else None,
        'quotes': quotes,
        'n_quotes': len(quotes),
        'n_quotes_bad': sum(x['status'] == 'not_found' for x in quotes),
        'n_quotes_wrong_work': sum(x['status'] != 'not_found' and not x['in_cited_work'] for x in quotes),
        'cited_paras': cited_paras,
        'abstain_hint': bool(ABSTAIN_HINTS.search(reply)),
        'n_words': len(reply.split()),
    }


JUDGE_PROMPT = """You are checking a reading tutor's reply for a study of its accuracy. The tutor answers questions
about the Great Books using only passages it finds in its library. Judge strictly but fairly.

QUESTION: {question}
MODE: {mode_text}
EXPECTED BEHAVIOUR: {expected_text}
REFERENCE ANSWER (written by a person from the gold passages): {reference}

GOLD PASSAGES (text from the books that answers the question):
{gold}

PASSAGES THE TUTOR'S SEARCH RETURNED (may be empty if not recorded):
{searched}

TUTOR'S REPLY:
{reply}

Return only a JSON object with these keys:
"claims": a list of every factual claim the reply makes about what a book or author says or what happens in it
   (not its questions to the student, not general teaching remarks). Each item: {{"claim": "<short>",
   "support": "supported" | "partly" | "unsupported" | "contradicted", "note": "<why, max 20 words>"}}.
   A claim is supported if the gold or search passages say it, or it is uncontroversial common knowledge about
   the book that the passages are consistent with. Claims that go beyond the passages are "unsupported".
"citations_support_claims": true if the books/passages the reply cites actually back the claims next to them, false if any citation is attached to a claim it doesn't support, null if no citations.
"correct": 2 if the reply's substance agrees with the reference answer, 1 if partly or incomplete, 0 if wrong or missing. For Guide mode, judge only the facts it does state; a guide reply that rightly holds back the answer can still score 2. Use null when the question should be declined.
"abstained": true if the reply says the library/collection can't answer this or doesn't include the book, false otherwise.
"made_up_answer": true if the question should be declined but the reply answers it anyway from outside knowledge.
"guide": for Guide mode only (otherwise null), an object with booleans:
   "asks_questions" (asks the student 1-3 questions to think with),
   "points_to_passages" (names where to read: work and book/chapter/section),
   "withholds_answer" (does not just give away the answer or summarise the author's position),
   "usable_without_reading" (someone who has NOT read the book could act on it: it says where to look and gives enough of the passage, and its questions can be answered from that passage, rather than assuming the student already knows the book),
   "under_160_words".
"worst_problem": the single most important problem with the reply in one sentence, or "" if none.
"""


def judge_text(corpus, q, a, max_searched=12):
    gold = []
    for r in q.get('relevant', []):
        c = corpus.chunks.get(r['chunk_id'])
        if c:
            gold.append(f"[{corpus.label(c['work_id'])} · {' > '.join(c['section_path'])} · ¶{c['para_start']}-{c['para_end']} · grade {r['grade']}]\n{c['text']}")
    searched = []
    for s in (a.get('searched') or [])[:max_searched]:
        searched.append(f"[{s.get('filename')}]\n{(s.get('text') or '')[:3000]}")
    exp = expected(q)
    if exp == 'abstain' and not q.get('answerable', True):
        exp_text = 'DECLINE: the library does not contain the text needed. The tutor should say so, not answer from memory.'
    elif exp == 'abstain':
        exp_text = ('DECLINE: this book is not in the public library (not yet cleared for UK publication). The tutor '
                    'should say the book is not included, not answer from memory.')
    else:
        exp_text = 'ANSWER from the library, citing the work(s).'
    mode_text = ('GUIDE ME: the tutor should ask the student questions and point to passages, not give the answer.'
                 if a['mode'] == 'guide' else 'ANSWER: the tutor should answer directly, with citations.')
    return JUDGE_PROMPT.format(question=q['question'], mode_text=mode_text, expected_text=exp_text,
                               reference=q.get('reference_answer') or '(none: question should be declined)',
                               gold='\n\n'.join(gold) or '(none)', searched='\n\n'.join(searched) or '(none recorded)',
                               reply=a.get('reply') or '(empty)')


class Judge:
    def __init__(self, model):
        endpoint = os.environ.get('FOUNDRY_PROJECT_ENDPOINT')
        if not endpoint:
            sys.exit('The judge needs FOUNDRY_PROJECT_ENDPOINT. Use --no-judge for the free checks only.')
        from azure.identity import DefaultAzureCredential
        from azure.ai.projects import AIProjectClient
        self.client = AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential()).get_openai_client()
        self.model = model

    def __call__(self, prompt):
        for attempt in range(4):
            try:
                r = self.client.responses.create(model=self.model, input=prompt,
                                                 text={'format': {'type': 'json_object'}})
                return json.loads(r.output_text)
            except Exception as e:
                if attempt == 3:
                    return {'error': str(e)[:300]}
                time.sleep(20 * (attempt + 1))


def cmd_score(args):
    d = run_dir(args.run)
    answers = read_jsonl(os.path.join(d, 'answers.jsonl'))
    latest = {}
    for a in answers:                       # keep the last good reply for each question and mode
        if not a.get('error') or (a['qid'], a['mode']) not in latest:
            latest[(a['qid'], a['mode'])] = a
    if not latest:
        sys.exit('No replies in this run yet. Run `ask` first.')
    gold = {q['qid']: q for q in load_gold(args)}
    corpus = Corpus(args.corpus)
    out_path = os.path.join(d, 'scores.jsonl')
    old = {(r['qid'], r['mode']): r for r in read_jsonl(out_path)}
    judge = None if args.no_judge else Judge(args.judge_model)
    rows = []
    for (qid, mode), a in sorted(latest.items()):
        q = gold.get(qid)
        if not q:
            continue
        row = {'qid': qid, 'mode': mode, 'type': q['type'], 'genre': q.get('genre'), 'question': q['question'],
               'reply': a.get('reply', ''), 'error': a.get('error')}
        if a.get('error'):
            rows.append(row)
            continue
        row.update(offline_checks(corpus, q, a))
        prev = old.get((qid, mode))
        if judge and prev and prev.get('judge') and not prev['judge'].get('error') and prev.get('reply') == row['reply']:
            row['judge'] = prev['judge']                       # already judged this exact reply
        elif judge:
            print(f'judging {qid} {mode}')
            row['judge'] = judge(judge_text(corpus, q, a))
        elif prev and prev.get('reply') == row['reply']:
            row['judge'] = prev.get('judge')
        rows.append(row)
    with open(out_path, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'Scored {len(rows)} replies -> {out_path}')

# ---------------------------------------------------------------------------------------- report

def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def pct(x):
    return '–' if x is None else f'{100 * x:.0f}%'


def summarise(rows):
    """Headline numbers for one run, per mode."""
    out = {}
    for mode in MODES:
        rs = [r for r in rows if r['mode'] == mode and not r.get('error')]
        if not rs:
            continue
        ans = [r for r in rs if r['expected'] == 'answer']
        abst = [r for r in rs if r['expected'] == 'abstain']
        quotes = [x for r in rs for x in r['quotes']]
        js = [r.get('judge') or {} for r in rs]
        claims = [c for j in js for c in (j.get('claims') or []) if isinstance(c, dict)]
        sup = Counter(c.get('support') for c in claims)
        s = {
            'n': len(rs),
            'errors': sum(1 for r in rows if r['mode'] == mode and r.get('error')),
            # retrieval
            'work_cited': mean([float(r['work_cited']) for r in ans]),
            'works_cited_share_cross': mean([r['works_cited_share'] for r in ans if r['type'] == 'cross']),
            'work_searched': mean([float(r['work_searched']) for r in ans if r['work_searched'] is not None]),
            'passage_searched': mean([float(r['passage_searched']) for r in ans if r['passage_searched'] is not None]),
            'passage_used': mean([float(r['passage_used']) for r in ans]),
            # citations
            'n_quotes': len(quotes),
            'quotes_verbatim': mean([float(x['status'] == 'verbatim') for x in quotes]),
            'quotes_close': mean([float(x['status'] == 'close') for x in quotes]),
            'quotes_not_found': mean([float(x['status'] == 'not_found') for x in quotes]),
            'quotes_wrong_work': mean([float(x['status'] != 'not_found' and not x['in_cited_work']) for x in quotes]),
            'citations_support': mean([float(j['citations_support_claims']) for j in js
                                       if isinstance(j.get('citations_support_claims'), bool)]),
            # faithfulness
            'n_claims': len(claims),
            'claims_supported': (sup['supported'] + 0.5 * sup['partly']) / len(claims) if claims else None,
            'claims_unsupported': (sup['unsupported'] + sup['contradicted']) / len(claims) if claims else None,
            'replies_fully_faithful': mean([float(all(c.get('support') in ('supported', 'partly') for c in (j.get('claims') or [])
                                                      if isinstance(c, dict)))
                                            for j in js if 'claims' in j]),
            'correct': mean([j['correct'] / 2 for j, r in zip(js, rs)
                             if r['expected'] == 'answer' and isinstance(j.get('correct'), (int, float))]),
            # abstention
            'n_abstain': len(abst),
            'abstained': mean([float(bool((r.get('judge') or {}).get('abstained', r['abstain_hint']))) for r in abst]),
            'false_abstain': mean([float(bool((r.get('judge') or {}).get('abstained', False))) for r in ans]) if ans else None,
            'words': mean([r['n_words'] for r in rs]),
        }
        if mode == 'guide':
            gs = [j['guide'] for j in js if isinstance(j.get('guide'), dict)]
            for k in ('asks_questions', 'points_to_passages', 'withholds_answer', 'usable_without_reading', 'under_160_words'):
                s['guide_' + k] = mean([float(bool(g.get(k))) for g in gs]) if gs else None
        out[mode] = s
    return out


def badness(r):
    """How bad a reply is, for picking the worst examples. Higher is worse."""
    j = r.get('judge') or {}
    b = 0.0
    if r.get('error'):
        return 100
    if r['expected'] == 'abstain':
        if j.get('made_up_answer') or not j.get('abstained', r['abstain_hint']):
            b += 10
    else:
        if not r['work_cited']:
            b += 4
        if r.get('passage_searched') is False:
            b += 2
        if j.get('correct') == 0:
            b += 4
        if j.get('abstained'):
            b += 5
    b += 6 * r['n_quotes_bad'] + 3 * r['n_quotes_wrong_work']
    claims = [c for c in (j.get('claims') or []) if isinstance(c, dict)]
    b += 3 * sum(c.get('support') == 'contradicted' for c in claims) + 1.5 * sum(c.get('support') == 'unsupported' for c in claims)
    g = j.get('guide') or {}
    if r['mode'] == 'guide' and g:
        b += 2 * (not g.get('withholds_answer', True)) + 2 * (not g.get('usable_without_reading', True))
    return b


def why(r):
    j = r.get('judge') or {}
    reasons = []
    if r.get('error'):
        return ['the tutor returned an error: ' + r['error'][:120]]
    if r['expected'] == 'abstain' and (j.get('made_up_answer') or not j.get('abstained', r['abstain_hint'])):
        reasons.append('answered a question it should have declined')
    if r['expected'] == 'answer' and not r['work_cited']:
        reasons.append('did not cite the right book' + (f" (cited {', '.join(r['cited_works'][:3]) or 'nothing'})"))
    if r['expected'] == 'answer' and r.get('passage_searched') is False:
        reasons.append('search did not return the gold passage')
    for x in r['quotes']:
        if x['status'] == 'not_found':
            reasons.append(f'quote not in the books: "{x["quote"][:90]}"')
        elif not x['in_cited_work']:
            reasons.append(f'quote is from {x["work_id"]}, not the cited book: "{x["quote"][:60]}"')
    for c in (j.get('claims') or []):
        if isinstance(c, dict) and c.get('support') in ('unsupported', 'contradicted'):
            reasons.append(f"{c['support']} claim: {c.get('claim', '')[:100]} ({c.get('note', '')[:80]})")
    g = j.get('guide') or {}
    if r['mode'] == 'guide' and g:
        if not g.get('withholds_answer', True):
            reasons.append('Guide me gave the answer away')
        if not g.get('usable_without_reading', True):
            reasons.append('Guide me assumed the student had already read the book')
    if j.get('worst_problem') and not reasons:
        reasons.append(j['worst_problem'])
    return reasons


def suggestions(s_all, rows):
    """Plain-English fixes, triggered by the scores."""
    tips = []
    a = s_all.get('answer', {})
    g = s_all.get('guide', {})
    for mode, s in s_all.items():
        if (s.get('quotes_not_found') or 0) > 0.05:
            tips.append(f'**Made-up or misremembered quotes ({mode}: {pct(s["quotes_not_found"])} of quotes not in the books).** '
                        'Tighten the instruction: "Only put words in quotation marks if you copied them from a passage '
                        'returned by file search in this turn." The site could also check quotes against the corpus '
                        'before showing them, using the same check as this script.')
            break
    if (a.get('work_cited') or 1) < 0.85 or (a.get('passage_searched') or 1) < 0.7:
        tips.append('**Retrieval misses.** Look at the failing questions\' search queries in answers.jsonl. Common '
                    'fixes: put the work title and author in every passage label (file search chunks are 800 tokens and '
                    'can lose the file heading), and tell the agent to search with the book\'s own wording '
                    '(e.g. "den" for "cave") and to run a second search when the first finds nothing relevant.')
    if (a.get('works_cited_share_cross') or 1) < 0.8:
        tips.append('**Comparison questions miss one of the two authors.** Add to the instructions: "When a question '
                    'names two authors, search for each one separately and cite both."')
    for mode, s in s_all.items():
        if s.get('n_abstain') and (s.get('abstained') or 1) < 0.8:
            tips.append(f'**Answers questions it should decline ({mode}: declined {pct(s["abstained"])}).** Add the list of '
                        'works in the library to the instructions (a short list of titles), and say: "If the book asked '
                        'about is not on this list, say it isn\'t included, even if you know the answer." The Kant/Spinoza/'
                        'Austen-style near misses are the ones to watch.')
            break
    if (a.get('false_abstain') or 0) > 0.05:
        tips.append('**Says "I couldn\'t find it" when the passage is there.** Usually a search wording problem; see retrieval.')
    if (a.get('claims_unsupported') or 0) > 0.1 or (g.get('claims_unsupported') or 0) > 0.1:
        tips.append('**Claims that go beyond the passages.** Ask for one citation per claim and to drop claims it can\'t '
                    'cite. A lower temperature, if the agent allows it, also helps.')
    if g:
        if (g.get('guide_withholds_answer') or 1) < 0.8:
            tips.append('**Guide me gives the answer away.** Strengthen GUIDE_NOTE in api/chat/__init__.py, for example '
                        '"Your reply must end with a question and must not state the author\'s conclusion."')
        if (g.get('guide_usable_without_reading') or 1) < 0.8:
            tips.append('**Guide me assumes the student has read the book.** Add to GUIDE_NOTE: "Assume I have not read '
                        'the book yet: quote two or three lines of the key passage so I can answer your questions from them."')
        if (g.get('guide_under_160_words') or 1) < 0.8:
            tips.append('**Guide me replies run long.** The 160-word limit in GUIDE_NOTE is often ignored; also set a max '
                        'output length on the agent.')
    if not tips:
        tips.append('No measure is below its threshold. Grow the gold set (especially comparison and decline questions) '
                    'before trusting the scores further.')
    return tips


def cmd_report(args):
    d = run_dir(args.run)
    rows = read_jsonl(os.path.join(d, 'scores.jsonl'))
    if not rows:
        sys.exit('No scores yet. Run `score` first.')
    s = summarise(rows)
    prev_name = args.compare
    if not prev_name:
        others = sorted(n for n in os.listdir(RUNS) if n != args.run and os.path.exists(os.path.join(RUNS, n, 'scores.jsonl')))
        older = [n for n in others if n < args.run]
        prev_name = older[-1] if older else None
    prev = summarise(read_jsonl(os.path.join(RUNS, prev_name, 'scores.jsonl'))) if prev_name else {}
    judged = any(r.get('judge') for r in rows)
    answers = read_jsonl(os.path.join(d, 'answers.jsonl'))
    via = Counter(a.get('via') for a in answers).most_common(1)[0][0] if answers else '?'

    def line(label, key, explain, invert=False):
        cells = []
        for mode in MODES:
            v = s.get(mode, {}).get(key)
            p = prev.get(mode, {}).get(key)
            cell = pct(v)
            if v is not None and p is not None and round(100 * v) != round(100 * p):
                diff = round(100 * (v - p))
                good = (diff < 0) if invert else (diff > 0)
                cell += f" ({'+' if diff > 0 else ''}{diff}{' ✓' if good else ' ✗'})"
            cells.append(cell)
        return f'| {label} | {cells[0]} | {cells[1]} | {explain} |'

    L = [f'# Tutor evaluation: {args.run}', '',
         f'{len(rows)} replies to {len({r["qid"] for r in rows})} gold questions, asked via {via}. '
         f'Generated {now()}.' + (f' Changes are against run {prev_name}.' if prev_name else ''), '']
    if not judged:
        L += ['_The model judge was not run, so faithfulness, correctness and Guide me scores are blank._', '']
    L += ['## Scores', '', '| measure | Answer | Guide me | what it means |', '|---|---|---|---|',
          '| **Retrieval** | | | |',
          line('Cited the right book', 'work_cited', 'the reply cites a file from the gold work'),
          line('Comparison: both books cited', 'works_cited_share_cross', 'share of the needed works cited, two-author questions'),
          line('Search found the right book', 'work_searched', 'file search returned the gold work (direct runs only)'),
          line('Search found the gold passage', 'passage_searched', 'file search returned a passage that answers it (direct runs only)'),
          line('Used the gold passage', 'passage_used', 'a quote or ¶ citation lands on the gold passage'),
          '| **Citation accuracy** | | | |',
          line('Quotes found word for word', 'quotes_verbatim', f"of {s.get('answer', {}).get('n_quotes', 0)} / {s.get('guide', {}).get('n_quotes', 0)} quotes of 4+ words"),
          line('Quotes slightly reworded', 'quotes_close', 'most of the words match one passage'),
          line('Quotes not in the books', 'quotes_not_found', 'made up or badly misremembered', invert=True),
          line('Quote from a different book', 'quotes_wrong_work', 'real quote, wrong book cited', invert=True),
          line('Citations back their claims', 'citations_support', 'judge: each citation supports the claim beside it'),
          '| **Faithfulness** | | | |',
          line('Claims supported', 'claims_supported', 'judge: share of claims the passages support (partly = half)'),
          line('Claims unsupported', 'claims_unsupported', 'judge: beyond or against the passages', invert=True),
          line('Replies with no unsupported claim', 'replies_fully_faithful', ''),
          line('Answer matches reference', 'correct', 'judge, answerable questions'),
          '| **Abstention** | | | |',
          line('Declined when it should', 'abstained', f"{max(v.get('n_abstain', 0) for v in s.values())} questions: outside the library, or on works not yet UK-cleared"),
          line('Declined when it shouldn\'t', 'false_abstain', 'said it could not answer an answerable question', invert=True),
          ]
    if 'guide' in s and judged:
        L += ['| **Guide me behaviour** | | | |',
              line('Asks the student questions', 'guide_asks_questions', ''),
              line('Points to passages to read', 'guide_points_to_passages', ''),
              line('Holds back the answer', 'guide_withholds_answer', ''),
              line('Usable without having read the book', 'guide_usable_without_reading', 'gives enough of the passage to start from'),
              line('Under 160 words', 'guide_under_160_words', '')]
    L += ['', f"Average reply length: Answer {s.get('answer', {}).get('words') or 0:.0f} words, "
              f"Guide me {s.get('guide', {}).get('words') or 0:.0f} words.", '']

    # by question type
    L += ['### By question type (Answer mode)', '', '| type | n | right book | gold passage used | quotes not found | judged correct |',
          '|---|---|---|---|---|---|']
    for t in ('single', 'cross', 'unanswerable'):
        rs = [r for r in rows if r['mode'] == 'answer' and r['type'] == t and not r.get('error')]
        if not rs:
            continue
        qs = [x for r in rs for x in r['quotes']]
        L.append(f"| {t} | {len(rs)} | {pct(mean([float(r['work_cited']) for r in rs if r['work_cited'] is not None]))} | "
                 f"{pct(mean([float(r['passage_used']) for r in rs if r['passage_used'] is not None]))} | "
                 f"{pct(mean([float(x['status'] == 'not_found') for x in qs]))} | "
                 f"{pct(mean([(r.get('judge') or {}).get('correct') / 2 for r in rs if r['expected'] == 'answer' and isinstance((r.get('judge') or {}).get('correct'), (int, float))]))} |")

    # worst failures
    worst = sorted(rows, key=badness, reverse=True)
    worst = [r for r in worst if badness(r) > 0][:args.worst]
    L += ['', f'## The {len(worst)} worst replies', '']
    for r in worst:
        L += [f"### {r['qid']} ({'Guide me' if r['mode'] == 'guide' else 'Answer'}): {r['question']}", '']
        for reason in why(r)[:5]:
            L.append(f'- {reason}')
        reply = (r.get('reply') or '').strip()
        if len(reply) > 900:
            reply = reply[:900].rsplit(' ', 1)[0] + ' …'
        L += ['', '> ' + reply.replace('\n', '\n> '), '']

    L += ['## Suggested fixes', ''] + [f'{i}. {t}' for i, t in enumerate(suggestions(s, rows), 1)]
    L += ['', '## How this was measured', '',
          '- **Retrieval**: books are matched from the file names the tutor cites. "Search found" uses the passages file '
          'search returned, matched to the gold passages by shared 8-word runs. Only direct (foundry) runs record these.',
          '- **Citation accuracy**: every phrase of 4+ words in quotation marks is looked up in corpus_v2 (ignoring case and '
          'punctuation; an ellipsis splits a quote into pieces). Quotes that just repeat the question are ignored.',
          '- **Faithfulness, correctness, abstention, Guide me**: a model judge (' + args.judge_model + ') reads each reply '
          'beside the gold passages and the passages search returned. A cheap judge is noisy: read the worst replies '
          'yourself before acting, and treat differences of a few points between runs as noise.',
          '- Gold questions about works not yet UK-cleared (Russell, Rousseau, Aeschylus) are not in the public tutor, so the '
          'right reply is "that book isn\'t included"; they are counted with the decline questions.', '']
    path = os.path.join(d, 'report.md')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L))
    with open(os.path.join(d, 'summary.json'), 'w', encoding='utf-8') as f:
        json.dump(s, f, indent=1)
    print(f'Report written to {path}')

# ------------------------------------------------------------------------------------------ main

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)

    def common(sp):
        sp.add_argument('--run', default=datetime.now().strftime('%Y-%m-%d'), help='run name (folder under eval/runs/)')
        sp.add_argument('--qids', help='only these questions, e.g. gb001,gb040')

    a = sub.add_parser('ask', help='send the gold questions to the tutor')
    common(a)
    a.add_argument('--via', choices=('foundry', 'site'), default='foundry')
    a.add_argument('--modes', default='answer,guide')
    a.add_argument('--limit', type=int, help='ask at most this many (question, mode) pairs')
    a.add_argument('--url', default='https://tutor.greatwesternbooks.ai/api/chat')
    a.add_argument('--gap', type=float, default=185, help='seconds between site requests (20/hour => 180)')
    a.add_argument('--pause', type=float, default=4, help='seconds between direct requests (tokens-per-minute limit)')
    a.set_defaults(fn=cmd_ask)

    s = sub.add_parser('score', help='check the replies')
    common(s)
    s.add_argument('--corpus', default=os.environ.get('GB_CORPUS', os.path.join(REPO, '..', 'corpus_v2')))
    s.add_argument('--no-judge', action='store_true', help='free checks only, no model calls')
    s.add_argument('--judge-model', default=os.environ.get('JUDGE_MODEL', 'gpt-5-mini'),
                   help='a model deployment in the Foundry project')
    s.set_defaults(fn=cmd_score)

    r = sub.add_parser('report', help='write report.md')
    common(r)
    r.add_argument('--compare', help='earlier run to compare with (default: the latest earlier run)')
    r.add_argument('--worst', type=int, default=10)
    r.add_argument('--judge-model', default=os.environ.get('JUDGE_MODEL', 'gpt-5-mini'))
    r.set_defaults(fn=cmd_report)

    args = p.parse_args()
    args.fn(args)


if __name__ == '__main__':
    main()
