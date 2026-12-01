# Testing the tutor against the gold questions

`eval_tutor.py` sends the 50 gold questions (`gold_eval_v1.jsonl`) to the tutor in both Answer and
Guide me modes, checks every reply, and writes a one-page report. Re-run it after any change to the
agent's instructions, its files or `GUIDE_NOTE`, and the report shows what moved.

## What it measures

| measure | how |
|---|---|
| Retrieval | Did the reply cite the right book? Did file search return the gold passage? Did a quote or ¶ citation land on it? |
| Citation accuracy | Every quote of 4+ words is looked up in `corpus_v2/chunks.jsonl`: word for word, slightly reworded, not in the books, or from a different book than the one cited. No model needed. |
| Faithfulness | A model judge lists the reply's claims and marks each one supported or not by the gold passages and the passages search returned. |
| Abstention | The 5 out-of-library questions, plus gold questions on works not yet UK-cleared (not in the public tutor), should get "that isn't in the collection". |
| Guide me | Asks questions, points to passages, holds back the answer, under 160 words, and can be followed by someone who hasn't read the book. |

## Running it

On a computer signed in to Azure (`az login`), from the repo folder:

```bash
pip install azure-ai-projects azure-identity
export FOUNDRY_PROJECT_ENDPOINT="https://<resource>.services.ai.azure.com/api/projects/<project>"   # same as the site
export FOUNDRY_AGENT_NAME="<agent name>"                                                         # same as the site
export GB_CORPUS=~/Desktop/Westernbooks_project/corpus_v2

python3 eval/eval_tutor.py ask    --run 2026-12-01     # about 20 minutes for 100 replies
python3 eval/eval_tutor.py score  --run 2026-12-01     # free checks + model judge
python3 eval/eval_tutor.py report --run 2026-12-01     # writes eval/runs/2026-12-01/report.md
```

- `ask` talks to the agent directly and adds the same Answer/Guide notes the website adds (read from
  `api/chat/__init__.py`), so the visitor limits don't apply. `--via site` posts to the public
  `/api/chat` instead, waiting 3 minutes between questions; it stops at the daily limit and carries on
  when you run it again.
- Every step can be stopped and resumed. `ask` skips questions that already have a reply.
- Smaller runs: `--qids gb001,gb040`, `--modes answer`, `--limit 10`. Free checks only: `score --no-judge`.
- The judge uses the `gpt-5-mini` deployment by default; `--judge-model <deployment>` for another.

Cost for a full run with gpt-5-mini: roughly $1 for the replies and $0.50 for the judge.

## Files in a run folder

`answers.jsonl` (replies, cited files, search results), `scores.jsonl` (per-reply checks),
`report.md`, `summary.json` (the headline numbers, used to compare runs).
