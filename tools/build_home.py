"""Fill the generated parts of the home page (frontend/index.html) and the tutor page (frontend/tutor/index.html).

    python3 tools/build_home.py

It rewrites only what sits between these markers, so the rest of the page can be edited by hand:

  <!-- passage:start --> ... <!-- passage:end -->    the passage shown before JavaScript picks a random one
  <!-- passages:start --> ... <!-- passages:end -->  every passage, as JSON for the "Another" button
  <!-- shelf:start --> ... <!-- shelf:end -->        the shelf of 98 spines (home page only)
  <!-- books:start --> ... <!-- books:end -->        titles, authors and links, so the tutor page can name the books it cites

Passages come from tools/passages.json. Check new ones against the corpus with tools/check_passages.py.
Books come from tools/books.json ("words" sets the thickness of each spine).
"""
import hashlib
import json
import math
import re
from html import escape as e
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "frontend" / "index.html"
TUTOR = ROOT / "frontend" / "tutor" / "index.html"
BOOKS = json.loads((ROOT / "tools" / "books.json").read_text(encoding="utf-8"))
BY_ID = {b["id"]: b for b in BOOKS}
PASSAGES = json.loads((ROOT / "tools" / "passages.json").read_text(encoding="utf-8"))

# The four colours on the shelf. Seven forms are too many colours to tell apart, so they fold into four.
KIND = {"drama": "plays", "poetry": "poetry", "novels": "novels",
        "philosophy": "ideas", "history": "ideas", "politics": "ideas", "economics-science": "ideas"}

# Stretches of the shelf, labelled underneath. (label, first year, last year)
ERAS = [("Greece and Rome", -9999, 499), ("1300–1700", 500, 1699), ("1700s", 1700, 1799),
        ("1800s", 1800, 1899), ("1900s", 1900, 9999)]


def short_author(a):
    if a.startswith("Alexander Hamilton"):
        return "Hamilton, Madison and Jay"
    return a.replace("Karl Marx, Friedrich Engels", "Marx and Engels")


def passage_data(p):
    b = BY_ID[p["book"]]
    return {"lines": p["lines"], "who": f'{short_author(b["authors"])}, {b["title"]}', "where": p["where"],
            "tr": b["translators"], "ask": p["ask"]}


def passage_html(d):
    n = len(" ".join(d["lines"]))
    cls = ("verse" if len(d["lines"]) > 1 else "") + (" long" if n > 150 else " short" if n < 70 else "")
    lines = "<br>".join(e(l) for l in d["lines"])
    if d["lines"][0][:1].islower():          # a fragment that starts mid-sentence
        lines = "…" + lines
    tr = f'tr. {e(d["tr"])}' if d["tr"] else ""
    return f'''<figure data-i="0">
        <blockquote class="{cls.strip()}">{lines}</blockquote>
        <figcaption><span class="p-who">{e(d["who"])}</span> <span class="p-where">{e(d["where"])}</span> <span class="p-tr">{tr}</span></figcaption>
        <a class="p-ask" href="/tutor/?send=1&amp;q={quote(d["ask"], safe="")}" data-q="{e(d["ask"])}">Talk about this passage <span aria-hidden="true">→</span></a>
      </figure>'''


def spine(b):
    words = max(b.get("words", 20000), 6000)
    grow = math.log(words / 4000)                       # thickness: longer books, thicker spines
    jitter = int(hashlib.md5(b["id"].encode()).hexdigest(), 16) % 19
    height = min(132, int(70 + 6 * grow + jitter))       # px; a little uneven, like a real shelf
    who = short_author(b["authors"])
    ask = f'I’d like to read {b["title"]} by {who}. Where should I start, and what should I look out for?'
    return (f'<li style="flex-grow:{grow:.2f}"><a class="spine" data-k="{KIND[b["form"]]}" style="height:{height}px" '
            f'href="/tutor/?send=1&amp;q={quote(ask, safe="")}" data-t="{e(b["title"])}" data-a="{e(who)}" data-w="{e(b["when"])}" '
            f'aria-label="{e(b["title"])}, {e(who)}, {e(b["when"])}. Ask the tutor where to start."></a></li>')


def shelf_html():
    books = sorted(BOOKS, key=lambda b: (b["year"], b["title"]))
    groups = []
    for label, lo, hi in ERAS:
        bs = [b for b in books if lo <= b["year"] <= hi]
        if not bs:
            continue
        grow = sum(math.log(max(b.get("words", 20000), 6000) / 4000) for b in bs)
        spines = "\n".join("          " + spine(b) for b in bs)
        groups.append(f'''      <div class="era-run" style="flex-grow:{grow:.2f}">
        <ul class="spines" aria-label="{e(label)}, {len(bs)} books">
{spines}
        </ul>
        <p class="era-name" aria-hidden="true">{e(label)}</p>
      </div>''')
    return '<div class="shelf">\n' + "\n".join(groups) + "\n      </div>"


def fill(page, name, content):
    pat = re.compile(rf"(<!-- {name}:start -->)(.*?)(<!-- {name}:end -->)", re.S)
    if not pat.search(page):
        raise SystemExit(f"Marker <!-- {name}:start --> not found in {PAGE}")
    return pat.sub(lambda m: m.group(1) + "\n      " + content + "\n      " + m.group(3), page, count=1)


def books_json():
    rows = [{"t": b["title"], "a": short_author(b["authors"]), "k": KIND[b["form"]], "u": b["url"], "w": b.get("words", 20000)} for b in BOOKS]
    return json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def main():
    data = [passage_data(p) for p in PASSAGES]
    js = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    for path in (PAGE, TUTOR):
        page = path.read_text(encoding="utf-8")
        page = fill(page, "passage", passage_html(data[0]))
        page = fill(page, "passages", f'<script type="application/json" id="passages">{js}</script>')
        if path == PAGE:
            page = fill(page, "shelf", shelf_html())
        else:
            page = fill(page, "books", f'<script type="application/json" id="books">{books_json()}</script>')
        path.write_text(page, encoding="utf-8")
    print(f"Home and tutor pages: {len(data)} passages, {len(BOOKS)} books")


if __name__ == "__main__":
    main()
