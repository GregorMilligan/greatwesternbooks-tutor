"""Check that every passage in tools/passages.json appears word for word in the corpus.

Usage: python3 tools/check_passages.py path/to/chunks.jsonl
Lines of verse are joined with spaces, and " … " marks a cut, so each piece
between cuts must appear in one chunk of the named book (whitespace is normalised).
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P = json.loads((ROOT / "tools" / "passages.json").read_text(encoding="utf-8"))
BOOKS = {b["id"] for b in json.loads((ROOT / "tools" / "books.json").read_text(encoding="utf-8"))}
norm = lambda s: re.sub(r"\s+", " ", s.replace("﻿", "").replace("⁠", "")).strip()

need = {p["book"] for p in P}
texts = {}
with open(sys.argv[1], encoding="utf-8") as f:
    for line in f:
        c = json.loads(line)
        if c["work_id"] in need:
            texts.setdefault(c["work_id"], []).append(norm(c["text"]))
bad = 0
for p in P:
    if p["book"] not in BOOKS:
        print("Not a UK-cleared book in books.json:", p["book"]); bad += 1; continue
    for piece in norm(" ".join(p["lines"])).split(" … "):
        if not any(piece in t for t in texts.get(p["book"], [])):
            print("Not found word for word:", p["book"], "|", piece[:70]); bad += 1
print(f"{len(P)} passages checked, {bad} problems")
sys.exit(1 if bad else 0)
