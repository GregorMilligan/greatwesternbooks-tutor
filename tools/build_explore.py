"""Build the Timeline and Great Conversation pages from tools/books.json and tools/conversation.py.

Run from the repository root:  python3 tools/build_explore.py
It writes frontend/books/, frontend/timeline/, frontend/conversations/ and frontend/great-conversation/.
books.json holds one entry per UK-cleared work: dates are approximate dates of
writing or first publication, and "form" is the type used for grouping.
"""
import hashlib, html, json, math, pathlib, re, sys
from urllib.parse import quote

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from conversation import CONVERSATIONS, EXCHANGES, FURTHER  # noqa: E402

BOOKS = json.loads((ROOT / "tools" / "books.json").read_text(encoding="utf-8"))
FORMS = [  # id, label, one-line description
    ("poetry", "Epic and poetry", "Long narrative poems and verse, from Homer to Milton"),
    ("drama", "Plays", "Greek tragedy and comedy, Shakespeare and the modern stage"),
    ("novels", "Novels and stories", "Prose fiction, from Don Quixote to Woolf"),
    ("history", "History", "Accounts of wars and empires by people who studied or lived them"),
    ("philosophy", "Philosophy and religion", "Arguments about knowledge, the good life, God and the soul"),
    ("politics", "Politics", "How power works, and how government should be built"),
    ("economics-science", "Economics and science", "Wealth, class and the origin of species"),
]
FORM_LABEL = {f: l for f, l, _ in FORMS}
ERAS = [  # label, first year, last year
    ("Ancient Greece", -800, -100), ("Rome", -99, 499), ("Middle Ages", 500, 1499),
    ("Renaissance", 1500, 1649), ("Enlightenment", 1650, 1799), ("Nineteenth century", 1800, 1899),
    ("Twentieth century", 1900, 2000),
]
e = html.escape


def find(key):
    hits = [b for b in BOOKS if b["id"] == key] or [b for b in BOOKS if b["id"].startswith(key)]
    assert len(hits) == 1, (key, [h["id"] for h in hits])
    return hits[0]


def short_author(b):
    a = b["authors"]
    return "Hamilton, Madison and Jay" if a.startswith("Alexander Hamilton") else a.replace("Karl Marx, Friedrich Engels", "Marx and Engels")


def tutor_link(q):
    return "/tutor/?q=" + quote(q, safe="")


def page(slug, title, desc, current, body):
    url = f"https://greatwesternbooks.ai/{slug}/"
    nav = []
    for href, label in [("/tutor/", "Tutor"), ("/books/", "Books"), ("/conversations/", "Conversations"), ("/timeline/", "Timeline"), ("/about/", "About")]:
        cur = ' aria-current="page"' if label == current else ""
        nav.append(f'<a href="{href}"{cur}>{label}</a>')
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Great Western Books">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{url}">
<meta name="twitter:card" content="summary">
<meta name="theme-color" content="#fcf8ef" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#15140f" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono&family=Spectral:wght@300;400;500&display=swap">
<link rel="stylesheet" href="/assets/site.css">
<script src="/assets/theme.js"></script>
<link rel="stylesheet" href="/assets/explore.css">
</head>
<body>
<header class="site-header"><div class="container">
  <a class="brand" href="/">Great Western Books</a>
  <nav class="nav" aria-label="Main">
    {chr(10).join('    ' + n for n in nav).strip()}
    <button class="theme-toggle" type="button" data-theme-toggle aria-label="Switch to dark reading mode">☾</button>
  </nav>
</div></header>
<main>
{body}
</main>
<aside class="support-band" aria-labelledby="support-h"><div class="container">
  <p class="label" id="support-h">Support this project</p>
  <p>Great Western Books is free, with no adverts and no sign-up. If it helps your reading, a small donation covers the hosting and AI running costs. <a href="https://buymeacoffee.com/gregormilligan" rel="noopener">Buy me a coffee ☕</a></p>
</div></aside>
<footer class="site-footer"><div class="container">
  <span>© 2026 <a href="https://www.gregormilligan.com/">Gregor Milligan</a> · Texts from <a href="https://standardebooks.org/">Standard Ebooks</a></span>
  <nav aria-label="Footer"><a href="/tutor/">Ask the tutor</a><a href="/books/">Books</a><a href="/conversations/">Conversations</a><a href="/great-conversation/">The Great Conversation</a><a href="/timeline/">Timeline</a><a href="/about/">About</a></nav>
</div></footer>
</body>
</html>
"""


# ---------- Timeline ----------
# The four kinds of book and their colours are shared with the home page shelf (tools/build_home.py).
KIND = {"drama": "plays", "poetry": "poetry", "novels": "novels",
        "philosophy": "ideas", "history": "ideas", "politics": "ideas", "economics-science": "ideas"}
KINDS = [("plays", "Plays"), ("poetry", "Poetry"), ("novels", "Novels and stories"), ("ideas", "Philosophy, history and science")]
# The chart's time scale: 50-year piles, with the empty stretch between Augustine and Dante
# drawn as a break in the axis so the centuries that have books get the room.
LO, HI, BIN = -800, 1950, 50
GAP = (450, 1300)
CHART_W, GAP_W, PAD = 1032, 64, 4          # chart units; 1 unit is 1px when the page is at full width
BINS_A, BINS_B = (GAP[0] - LO) // BIN, (HI - GAP[1]) // BIN
BIN_W = (CHART_W - GAP_W - 2 * PAD) / (BINS_A + BINS_B)

def jitter(key, n):
    return int(hashlib.md5(key.encode()).hexdigest(), 16) % n


def ask_link(b):
    return tutor_link(f'I’d like to read {b["title"]} by {short_author(b)}. Where should I start, and what should I look out for?')


def row(b):
    tr = f'<span class="tr-by">tr. {e(b["translators"])}</span>' if b["translators"] else ""
    return (f'<li class="tl-row" id="{e(b["id"])}" data-k="{KIND[b["form"]]}">'
            f'<span class="tl-when">{e(b["when"])}</span>'
            f'<span class="mini" data-k="{KIND[b["form"]]}" aria-hidden="true"></span>'
            f'<span class="tl-what"><a class="tl-title" href="{e(b["url"])}" rel="noopener">{e(b["title"])}</a> '
            f'<span class="tl-author">{e(short_author(b))}</span>{tr}</span>'
            f'<a class="tl-ask" href="{ask_link(b)}" aria-label="Ask the tutor about {e(b["title"])}">Ask</a></li>')


def chart_x(year):
    """Horizontal position of a year on the chart, in chart units."""
    if year < GAP[0]:
        return PAD + (year - LO) / BIN * BIN_W
    return PAD + BINS_A * BIN_W + GAP_W + (year - GAP[1]) / BIN * BIN_W


def thickness(b):
    """Longer books make thicker blocks, as on the home page shelf."""
    return max(5.0, min(15.0, 3.8 + 2.3 * math.log(b.get("words", 20000) / 8000)))


def piles():
    """Each book is a block lying flat, stacked on the 50 years it was written in.
    Shakespeare's 38 works go in one box, or their pile would dwarf everything else."""
    shakes = [b for b in BOOKS if b["id"].startswith("william-shakespeare")]
    bins = {}
    for b in sorted([b for b in BOOKS if b not in shakes] + [None], key=lambda b: (b["year"], b["title"]) if b else (1590, "")):
        year = b["year"] if b else 1590
        bins.setdefault(year - (year - LO) % BIN, []).append(b)
    stacks, top, tops = [], 0.0, {}
    for start, bs in sorted(bins.items()):
        x0, y = chart_x(start), 0.0
        for b in bs:
            if b is None:   # Shakespeare's box
                w, h = BIN_W * 0.9, 36.0
                x = x0 + (BIN_W - w) / 2
                stacks.append((y + h, f'<a class="brick box" data-k="plays" href="#shakespeare" data-t="William Shakespeare" '
                               f'data-a="37 plays and the Sonnets, in one box here" data-w="c. 1590–1613" '
                               f'aria-label="William Shakespeare, 38 plays and poems, about 1590 to 1613">'
                               f'<rect rx="1.5" x="{x:.1f}" width="{w:.1f}" height="{h:.1f}" data-y="{y:.1f}"/>'
                               f'<rect class="slips" x="{x + 2.5:.1f}" width="{w - 5:.1f}" height="{h - 5:.1f}" data-y="{y + 2.5:.1f}"/></a>'))
            else:
                k = KIND[b["form"]]
                w = BIN_W * 0.78 + jitter(b["id"], 5) * 0.9
                x = x0 + jitter(b["id"][::-1], int((BIN_W - w) * 10) + 1) / 10
                h = thickness(b)
                band = f'<rect class="band" x="{x + w * 0.2:.1f}" width="{w * 0.1:.1f}" height="{h:.1f}" data-y="{y:.1f}"/>' if k == "plays" else ""
                stacks.append((y + h, f'<a class="brick" data-k="{k}" href="#{e(b["id"])}" data-t="{e(b["title"])}" '
                               f'data-a="{e(short_author(b))}" data-w="{e(b["when"])}" aria-label="{e(b["title"])}, {e(short_author(b))}, {e(b["when"])}">'
                               f'<rect rx="1" x="{x:.1f}" width="{w:.1f}" height="{h:.1f}" data-y="{y:.1f}"/>{band}</a>'))
            y += h + 1.5
        top, tops[start] = max(top, y), y
    height = math.ceil(top + 34)
    base = height - 4                       # the axis is 4 units thick at the bottom

    def flip(m):                            # y measured up from the axis becomes SVG's y measured down from the top
        hgt, y = float(m.group(1)), float(m.group(2))
        return f'height="{hgt:.1f}" y="{base - y - hgt:.1f}"'
    bricks = re.sub(r'height="([\d.]+)" data-y="([\d.]+)"', flip, "".join(s for _, s in stacks))
    gx0, gx1 = chart_x(GAP[0] - 0.01), chart_x(GAP[1])
    axis = (f'<rect class="axis" x="0" y="{base}" width="{gx0 + 6:.1f}" height="4"/>'
            f'<rect class="axis" x="{gx1 - 6:.1f}" y="{base}" width="{CHART_W - gx1 + 6:.1f}" height="4"/>'
            f'<path class="axis-break" d="M{gx0 + 2:.1f} {base + 9} l8 -14 M{gx1 - 10:.1f} {base + 9} l8 -14 M{gx0 + 14:.1f} {base + 2} H{gx1 - 14:.1f}"/>')
    pct = lambda v: f"{v / CHART_W * 100:.2f}%"
    ticks = [(-800, "800 BC"), (-600, "600 BC"), (-400, "400 BC"), (-200, "200 BC"), (1, "AD 1"), (200, "200"), (400, "400"),
             (1300, "1300"), (1400, "1400"), (1500, "1500"), (1600, "1600"), (1700, "1700"), (1800, "1800"), (1900, "1900")]
    tick_html = "".join(f'<span class="pile-tick" style="left:{pct(chart_x(y))}">{lab}</span>' for y, lab in ticks)
    note = (f'<p class="pile-note" style="left:{pct(gx0 - 40)};width:{pct(gx1 - gx0 + 80)};bottom:{46 / height * 100:.1f}%">'
            f'No books in the library for almost 900 years</p>')
    names = {-750: "Homer", -450: "Athens", -50: "Virgil", 400: "Augustine", 1300: "Dante", 1400: "Chaucer", 1550: "Shakespeare"}
    note += "".join(f'<span class="pile-name" style="left:{pct(chart_x(y) + BIN_W / 2)};bottom:{(tops[y] + 9) / height * 100:.1f}%">{n}</span>'
                    for y, n in names.items())
    return (f'<div class="piles" role="group" aria-label="The 98 books stacked by the 50 years they were written in">'
            f'<div class="piles-plot"><svg viewBox="0 0 {CHART_W} {height}" focusable="false">'
            f'<defs><pattern id="slips" width="2.6" height="8" patternUnits="userSpaceOnUse"><rect width="1.1" height="8"/></pattern></defs>'
            f'{bricks}{axis}</svg>{note}</div><div class="pile-ticks" aria-hidden="true">{tick_html}</div></div>')

def timeline_body():
    counts = {k: sum(KIND[b["form"]] == k for b in BOOKS) for k, _ in KINDS}
    tabs = [f'<button type="button" data-filter="all" aria-pressed="true">All <span>{len(BOOKS)}</span></button>']
    tabs += [f'<button type="button" data-filter="{k}" aria-pressed="false"><span class="mini" data-k="{k}" aria-hidden="true"></span>{e(l)} <span>{counts[k]}</span></button>'
             for k, l in KINDS]

    eras = []
    for label, a, z in ERAS:
        books = sorted([b for b in BOOKS if a <= b["year"] <= z], key=lambda b: (b["year"], b["title"]))
        if not books:
            continue
        items, shakes, placed = [], [b for b in books if b["id"].startswith("william-shakespeare")], False
        for b in books:
            if b["id"].startswith("william-shakespeare"):
                if not placed:  # one grouped entry for Shakespeare's 38 works
                    placed = True
                    inner = "".join(row(s) for s in shakes)
                    items.append(f'<li class="tl-row tl-group" id="shakespeare" data-k="plays poetry"><span class="tl-when">c. 1590–1613</span>'
                                 f'<span class="mini" data-k="plays" aria-hidden="true"></span>'
                                 f'<span class="tl-what"><span class="tl-title">William Shakespeare</span> '
                                 f'<span class="tl-author">37 plays and the Sonnets, in the rough order he wrote them</span>'
                                 f'<details><summary>Show all 38</summary><ol class="tl-list tl-inner">{inner}</ol></details></span></li>')
                continue
            items.append(row(b))
        eras.append(f'<section class="tl-era" aria-labelledby="era-{a}"><h3 id="era-{a}">{e(label)} <span>{len(books)}</span></h3>'
                    f'<ol class="tl-list">{"".join(items)}</ol></section>')

    return f"""<div class="container">
  <div class="hero hero-tight">
    <h1>Two and a half thousand years of books</h1>
    <p class="lede">Every work in the library, placed by when it was written or first published. Ancient dates are scholars' estimates, and some books came out over many years.</p>
  </div>

  <section class="piles-section" aria-labelledby="span-h">
    <h2 class="sr-only" id="span-h">The whole span at a glance</h2>
    <ul class="shelf-key" aria-label="Colour key">{''.join(f'<li><span class="sw" data-k="{k}"></span>{e(l)}</li>' for k, l in KINDS)}<li><span class="sw sw-box"></span>Shakespeare’s 38 plays and poems, in one box</li></ul>
    <a class="skip-shelf sr-only" href="#tl-h">Skip to the list</a>
    <div class="piles-scroll">{piles()}</div>
    <p class="shelf-caption" id="pile-caption" aria-live="polite"><span class="hint-hover">Each block is a book, and longer books are thicker. Point at one to see what it is, or click to find it in the list.</span><span class="hint-touch">Each block is a book, and longer books are thicker. Swipe along, and tap one to find it in the list.</span></p>
  </section>

  <section aria-labelledby="tl-h" class="tl-section">
    <div class="home-section-head"><h2 id="tl-h">In order of writing</h2><a class="textlink" href="/books/">The shelf and full list →</a></div>
    <div class="tl-tabs" role="group" aria-label="Show only one kind of book">{''.join(tabs)}</div>
    <p class="note" id="tl-count" aria-live="polite"></p>
    {''.join(eras)}
  </section>
</div>
<script>
(function () {{
  var tabs = document.querySelectorAll(".tl-tabs button"), bricks = document.querySelectorAll(".brick"), count = document.getElementById("tl-count");
  function apply(f) {{
    var shown = 0;
    document.querySelectorAll(".tl-row").forEach(function (li) {{
      var on = f === "all" || (" " + li.getAttribute("data-k") + " ").indexOf(" " + f + " ") >= 0;
      li.hidden = !on;
      if (on && !li.classList.contains("tl-group")) shown++;
    }});
    document.querySelectorAll(".tl-era").forEach(function (s) {{ s.hidden = !s.querySelector(".tl-era > .tl-list > .tl-row:not([hidden])"); }});
    bricks.forEach(function (b) {{ b.classList.toggle("dim", f !== "all" && b.getAttribute("data-k") !== f && !(f === "poetry" && b.classList.contains("box"))); }});
    tabs.forEach(function (t) {{ t.setAttribute("aria-pressed", t.getAttribute("data-filter") === f ? "true" : "false"); }});
    count.textContent = f === "all" ? "" : "Showing " + shown + " of {len(BOOKS)} books.";
  }}
  tabs.forEach(function (t) {{ t.addEventListener("click", function () {{ apply(t.getAttribute("data-filter")); }}); }});

  // Name the block under the pointer or keyboard focus.
  var cap = document.getElementById("pile-caption"), idle = cap.innerHTML, box = document.querySelector(".piles");
  function name(a) {{
    cap.innerHTML = "";
    var t = document.createElement("strong"); t.textContent = a.getAttribute("data-t"); cap.appendChild(t);
    cap.appendChild(document.createTextNode(" · " + a.getAttribute("data-a") + " · " + a.getAttribute("data-w")));
  }}
  bricks.forEach(function (a) {{ a.addEventListener("mouseenter", function () {{ name(a); }}); a.addEventListener("focus", function () {{ name(a); }}); }});
  box.addEventListener("mouseleave", function () {{ cap.innerHTML = idle; }});
  box.addEventListener("focusout", function (ev) {{ if (!box.contains(ev.relatedTarget)) cap.innerHTML = idle; }});

  // Jumping to a book clears the filter and opens Shakespeare's list if needed.
  function reveal(id) {{
    var el = document.getElementById(id); if (!el || !el.classList.contains("tl-row")) return;
    if (el.hidden) apply("all");
    var d = el.closest("details") || (el.classList.contains("tl-group") && el.querySelector("details")); if (d) d.open = true;
    el.scrollIntoView({{ block: "center" }});
    el.classList.add("flash"); setTimeout(function () {{ el.classList.remove("flash"); }}, 1800);
  }}
  window.addEventListener("hashchange", function () {{ reveal(location.hash.slice(1)); }});
  if (location.hash) reveal(location.hash.slice(1));
}})();
</script>"""


# ---------- Conversations and the Great Conversation ----------
VOICE_KIND = {"drama": "plays", "poetry": "poetry", "novels": "novels",
              "philosophy": "ideas", "history": "ideas", "politics": "ideas", "economics-science": "ideas"}


def voice_name(b):
    """A short name for the relay under each conversation."""
    a = b["authors"]
    special = {"Alexander Hamilton": "The Federalist", "Karl Marx": "Marx and Engels", "Augustine of Hippo": "Augustine",
               "Dante Alighieri": "Dante", "Miguel de Cervantes Saavedra": "Cervantes", "Geoffrey Chaucer": "Chaucer"}
    for k, v in special.items():
        if a.startswith(k):
            return v
    return a.split(",")[0].split()[-1]


def short_when(w):
    """"written 1513, published 1532" -> "1513", for the narrow labels under the relay."""
    return w.replace("written ", "").split(",")[0].split(" (")[0]


def ask_now(q):
    return "/tutor/?send=1&q=" + quote(q, safe="")


def relay(c):
    """The books in a conversation as a short shelf, in order of writing."""
    books = sorted(((find(k), note) for k, note in c["books"]), key=lambda t: t[0]["year"])
    items = []
    for b, note in books:
        h = min(78, 34 + int(7 * math.log(max(b.get("words", 20000), 6000) / 6000)))
        items.append(f'<li><a class="voice" href="/timeline/#{e(b["id"])}" data-note="{e(note)}" data-t="{e(b["title"])}" data-a="{e(short_author(b))}" data-w="{e(b["when"])}" '
                     f'aria-label="{e(short_author(b))}, {e(b["title"])}, {e(b["when"])}: {e(note)}">'
                     f'<span class="v-shelf"><span class="v-spine" data-k="{VOICE_KIND[b["form"]]}" style="height:{h}px"></span></span>'
                     f'<span class="v-who">{e(voice_name(b))}</span><span class="v-yr">{e(short_when(b["when"]))}</span></a></li>')
    return f'<ol class="relay" aria-label="The books in this conversation, oldest first">{"".join(items)}</ol>'


def conversations_body():
    arts = []
    for c in CONVERSATIONS:
        rows = []
        for key, note in sorted(c["books"], key=lambda t: find(t[0])["year"]):
            b = find(key)
            rows.append(f'<li><a href="/timeline/#{e(b["id"])}">{e(short_author(b))}, <em>{e(b["title"])}</em></a>'
                        f' <span class="v-when">{e(b["when"])}</span><span class="what">{e(note)}</span></li>')
        more = "".join(f'<li>{e(a)}, <em>{e(t)}</em> <span class="v-when">{e(y)}</span><span class="what">{e(n)}</span></li>'
                       for a, t, y, n in FURTHER[c["id"]])
        arts.append(f"""<article class="convo" id="{c['id']}" aria-labelledby="{c['id']}-h">
  <div class="convo-top">
    <div>
      <h2 id="{c['id']}-h">{e(c['name'])}</h2>
      <p class="convo-q">{e(c['question'])}</p>
      <p class="convo-intro">{e(c['intro'])}</p>
    </div>
    <a class="convo-ask" href="{ask_now(c['ask'])}"><span class="convo-ask-label">Ask the tutor</span>{e(c['ask'])} <span aria-hidden="true">→</span></a>
  </div>
  <div class="relay-scroll">{relay(c)}</div>
  <p class="relay-caption" aria-live="polite"><span class="hint-hover">Oldest on the left. Point at a book to see what it adds.</span><span class="hint-touch">Oldest on the left. Swipe along; tap a book to find it on the timeline.</span></p>
  <details class="drop"><summary>The books, with a line on each <span>{len(rows)}</span></summary><ol class="voices">{''.join(rows)}</ol></details>
  <details class="drop drop-more"><summary>Carry it on: more recent books <span>{len(FURTHER[c['id']])}</span></summary>
    <p class="note">These aren't in the library, so the tutor can't quote them. They're suggestions for reading further.</p>
    <ul class="voices">{more}</ul></details>
</article>""")
    toc = "".join(f'<li><a href="#{c["id"]}"><span class="toc-name">{e(c["name"])}</span><span class="toc-q">{e(c["question"])}</span></a></li>' for c in CONVERSATIONS)

    ex = []
    for a, b, note in sorted(EXCHANGES, key=lambda t: find(t[0])["year"]):
        A, B = find(a), find(b)
        ex.append(f'<li><p class="pair"><a href="/timeline/#{e(A["id"])}">{e(short_author(A))}</a>'
                  f' <span class="answers">answers</span> '
                  f'<a href="/timeline/#{e(B["id"])}">{e(short_author(B))}</a>'
                  f' <span class="v-when">{e(B["when"])} → {e(A["when"])}</span></p><p>{e(note)}</p></li>')

    return f"""<div class="container">
  <div class="hero hero-tight convo-hero">
    <h1>Follow one question through the books</h1>
    <p class="lede">The Great Books aren't separate monuments. They form what's been called the Great Conversation: one long argument in which each writer <span class="mark">answers, borrows from or quarrels with</span> the ones who came before. Pick a question below and listen in.</p>
    <p class="convo-how">Read the short guide, put the question to the tutor, then read the books in order, earliest first. <a href="/great-conversation/">What is the Great Conversation?</a></p>
  </div>

  <nav class="convo-toc" aria-labelledby="toc-h">
    <h2 class="sr-only" id="toc-h">The ten conversations</h2>
    <ol>{toc}</ol>
  </nav>

  <div class="convos">{''.join(arts)}</div>

  <section class="convo-ex" aria-labelledby="ex-h">
    <div class="home-section-head"><h2 id="ex-h">Who answers whom</h2><a class="textlink" href="/timeline/">The timeline →</a></div>
    <p class="note">Places where one author in this library openly takes up another, in order of writing.</p>
    <ol class="exchanges">{''.join(ex)}</ol>
  </section>
</div>
<script>
(function () {{
  // Under each conversation, name the book under the pointer or keyboard focus, with what it adds.
  document.querySelectorAll(".convo").forEach(function (art) {{
    var cap = art.querySelector(".relay-caption"), idle = cap.innerHTML, list = art.querySelector(".relay");
    function show(a) {{
      cap.innerHTML = "";
      var t = document.createElement("strong"); t.textContent = a.getAttribute("data-a") + ", " + a.getAttribute("data-t");
      cap.appendChild(t);
      cap.appendChild(document.createTextNode(" (" + a.getAttribute("data-w") + "): " + a.getAttribute("data-note")));
    }}
    art.querySelectorAll(".voice").forEach(function (a) {{
      a.addEventListener("mouseenter", function () {{ show(a); }});
      a.addEventListener("focus", function () {{ show(a); }});
    }});
    list.addEventListener("mouseleave", function () {{ cap.innerHTML = idle; }});
    list.addEventListener("focusout", function (ev) {{ if (!list.contains(ev.relatedTarget)) cap.innerHTML = idle; }});
  }});
}})();
</script>"""


def great_conversation_body():
    return """<div class="container">
  <div class="hero hero-tight">
    <h1>The Great Conversation</h1>
    <p class="lede">Where the idea of the Great Books as one long conversation came from, what its critics said, and how this site uses it.</p>
  </div>

  <div class="prose prose-flush">
    <h2>Where the idea comes from</h2>
    <p>In 1952 Encyclopaedia Britannica published <em>Great Books of the Western World</em>, a 54-volume set edited by Robert Maynard Hutchins and Mortimer Adler of the University of Chicago. Hutchins called his opening volume <em>The Great Conversation</em>. His argument was that the Western tradition is best understood as a dialogue running from Homer to the present, and that a free society needs citizens who can join in it rather than leave it to specialists.</p>
    <p>Adler's team then built an index called the <em>Syntopicon</em>. It broke the books down into 102 &ldquo;great ideas&rdquo;, such as justice, love, God and the state, and listed where each author discusses each one. The point was that you could follow a single question through every author in the set, a method Adler called syntopical reading.</p>
    <p>A second edition in 1990 grew to 60 volumes and added twentieth-century writers.</p>

    <h2>The criticisms</h2>
    <p>The project has been criticised from the start. In <em>The New Yorker</em> in 1952, Dwight Macdonald praised the choice of books but mocked the Syntopicon's attempt to file all of Western thought under a fixed list of ideas. Later critics pointed out that the original list was almost entirely European men, and that &ldquo;Western&rdquo; leaves out the conversations these authors had with other traditions. It's worth reading the books with those limits in mind.</p>

    <h2>How this site uses it</h2>
    <p>The texts here are Standard Ebooks' public-domain collection based on the Great Books, not Britannica's edition. The <a href="/conversations/">conversations</a> on this site are our own groupings, not taken from the Syntopicon. Each one picks a big question, shows which books take part, gives you a question to put to the tutor, and suggests more recent books that carry the argument on.</p>
    <p style="margin-top:28px"><a class="button" href="/conversations/">Explore the conversations</a></p>

    <h2 id="sources">Sources and further reading</h2>
    <ul class="sources">
      <li>Robert M. Hutchins, <em>The Great Conversation: The Substance of a Liberal Education</em>, volume 1 of <em>Great Books of the Western World</em> (Encyclopaedia Britannica, 1952).</li>
      <li>Mortimer J. Adler (ed.), <em>The Great Ideas: A Syntopicon of Great Books of the Western World</em>, volumes 2 and 3 (1952).</li>
      <li>Mortimer J. Adler and Charles Van Doren, <em>How to Read a Book</em> (revised edition, 1972), which explains syntopical reading.</li>
      <li>Dwight Macdonald, <a href="https://www.writing.upenn.edu/~afilreis/50s/macdonald-great-books.html">&ldquo;The Book-of-the-Millennium Club&rdquo;</a>, <em>The New Yorker</em>, 29 November 1952.</li>
      <li><a href="https://en.wikipedia.org/wiki/Great_Books_of_the_Western_World">Great Books of the Western World</a>, Wikipedia, for the editions and their contents.</li>
      <li><a href="https://standardebooks.org/">Standard Ebooks</a>, for the texts used on this site.</li>
    </ul>
  </div>
</div>"""


# ---------- Books: the library as a bookcase ----------
# Shelves follow the home page shelf (tools/build_home.py), so the two pages split the books the same way.
SHELVES = [("Greece and Rome", -9999, 499), ("1300–1700", 500, 1699), ("1700s", 1700, 1799), ("1800s", 1800, 1899), ("1900s", 1900, 9999)]
LIVED = {"Homer": "c. 8th century BC", "Herodotus": "c. 484–425 BC", "Sophocles": "c. 497–406 BC", "Thucydides": "c. 460–400 BC",
         "Aristophanes": "c. 446–386 BC", "Plato": "c. 428–348 BC", "Aristotle": "384–322 BC", "Virgil": "70–19 BC",
         "Epictetus": "c. 50–135", "Marcus Aurelius": "121–180"}
SURNAME = {"Augustine of Hippo": "Augustine", "Dante Alighieri": "Dante", "Miguel de Cervantes Saavedra": "Cervantes", "Marcus Aurelius": "Marcus"}


def full_authors(b):
    names = [a.strip() for a in b["authors"].split(",")]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def sort_name(b):
    first = b["authors"].split(",")[0].strip()
    return (SURNAME.get(first) or first.split()[-1]).lower()


def spine_size(b):
    words = b.get("words", 20000)
    w = max(19.0, min(42.0, 13 + 5 * math.log(words / 5000)))
    h = 128 + jitter(b["id"], 40) + min(18.0, max(0.0, 3 * math.log(words / 10000)))
    return round(w), round(h)


def books_body():
    order = sorted(BOOKS, key=lambda b: (b["year"], b["title"]))
    where = {}
    for c in CONVERSATIONS:
        for key, note in c["books"]:
            where.setdefault(find(key)["id"], []).append([c["name"], c["id"], note])
    data = []
    for b in order:
        data.append({"id": b["id"], "t": b["title"], "a": full_authors(b), "w": b["when"], "tr": b["translators"], "u": b["url"],
                     "k": KIND[b["form"]], "c": where.get(b["id"], []),
                     "q": f'I’d like to read {b["title"]} by {short_author(b)}. Where should I start, and what should I look out for?'})
    index = {b["id"]: i for i, b in enumerate(order)}

    shelves = []
    for label, lo, hi in SHELVES:
        bs = [b for b in order if lo <= b["year"] <= hi]
        spines = []
        for b in bs:
            w, h = spine_size(b)
            spines.append(f'<li><button type="button" class="cspine" data-k="{KIND[b["form"]]}" data-i="{index[b["id"]]}" style="--w:{w}px;--h:{h}px" '
                          f'aria-expanded="false" aria-controls="drawer" aria-label="{e(b["title"])}, {e(short_author(b))}">'
                          f'<span class="ct" aria-hidden="true">{e(b["title"])}</span></button></li>')
        shelves.append(f'<section class="case-sec" aria-label="{e(label)}, {len(bs)} books"><h3 class="case-era">{e(label)} <span>{len(bs)}</span></h3>'
                       f'<ul class="case-row">{"".join(spines)}</ul></section>')

    authors = {}
    for b in sorted(BOOKS, key=lambda b: (sort_name(b), b["year"], b["title"])):
        authors.setdefault(full_authors(b), []).append(b)
    az = []
    for name, bs in authors.items():
        rows = "".join(f'<li><a href="{e(b["url"])}" rel="noopener">{e(b["title"])}</a>'
                       + (f' <span class="tr">tr. {e(b["translators"])}</span>' if b["translators"] else "")
                       + f' <a class="az-ask" href="#{e(b["id"])}" data-open="{index[b["id"]]}" aria-label="More about {e(b["title"])}">More</a></li>' for b in bs)
        works = f'<details><summary>{len(bs)} plays and poems</summary><ul>{rows}</ul></details>' if len(bs) > 10 else f'<ul>{rows}</ul>'
        dates = f' <span class="dates">{e(LIVED[name])}</span>' if name in LIVED else ""
        find_text = " ".join([name] + [b["title"] + " " + b["translators"] for b in bs])
        az.append(f'<li class="az-author" data-find="{e(find_text.lower())}"><h3>{e(name)}{dates}</h3>{works}</li>')

    js = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"""<div class="container">
  <div class="hero hero-tight lib-hero">
    <h1>98 works, from Homer to Woolf</h1>
    <p class="lede">These are the books the tutor reads. All are public-domain editions from Standard Ebooks, and each title links to its free ebook. <a href="/about/#texts">About the texts</a></p>
  </div>

  <div class="lib-tools">
    <input type="search" id="find" class="lib-find" placeholder="Find a book or author" autocomplete="off" aria-label="Find a book or author" aria-describedby="find-count">
    <ul class="shelf-key" aria-label="Colour key">{''.join(f'<li><span class="sw" data-k="{k}"></span>{e(l)}</li>' for k, l in KINDS)}</ul>
  </div>
  <p class="find-count" id="find-count" aria-live="polite"><span class="hint-hover">Oldest on the left, and thicker spines are longer books. Pick one to take it off the shelf.</span><span class="hint-touch">Oldest first, and thicker spines are longer books. Swipe along a shelf, and tap a book to take it off.</span></p>

  <section class="bookcase" id="bookcase" aria-label="The shelves">
    {''.join(shelves)}
    <div class="drawer" id="drawer" role="region" aria-label="The book you picked" hidden></div>
  </section>

  <section class="az" aria-labelledby="az-h">
    <div class="home-section-head"><h2 id="az-h">Authors A to Z</h2><a class="textlink" href="/timeline/">In order of writing →</a></div>
    <ol class="az-list" id="az-list">{''.join(az)}</ol>
  </section>
</div>
<script type="application/json" id="lib-data">{js}</script>
<script>
(function () {{
  var DATA = JSON.parse(document.getElementById("lib-data").textContent);
  var drawer = document.getElementById("drawer"), spines = document.querySelectorAll(".cspine"), open = null;
  function el(tag, cls, text) {{ var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }}

  // The drawer opens under the row of shelves that holds the book.
  function place(sec) {{
    var last = sec;
    document.querySelectorAll(".case-sec").forEach(function (s) {{ if (s.offsetTop === sec.offsetTop) last = s; }});
    last.after(drawer);
  }}
  function show(i, focus) {{
    var b = DATA[i], btn = document.querySelector('.cspine[data-i="' + i + '"]');
    spines.forEach(function (s) {{ s.setAttribute("aria-expanded", "false"); s.classList.remove("out"); }});
    btn.setAttribute("aria-expanded", "true"); btn.classList.add("out");
    drawer.textContent = "";
    drawer.setAttribute("data-k", b.k);
    var close = el("button", "d-close", "Close"); close.type = "button";
    close.addEventListener("click", function () {{ hide(true); }});
    var h = el("h3", "d-title", b.t);
    var meta = el("p", "d-meta", b.a + " · " + b.w + (b.tr ? " · tr. " + b.tr : ""));
    var acts = el("p", "d-acts");
    var ask = el("a", "button", "Ask the tutor where to start"); ask.href = "/tutor/?send=1&q=" + encodeURIComponent(b.q);
    var read = el("a", "textlink", "Read it free"); read.href = b.u; read.rel = "noopener"; read.target = "_blank";
    var tl = el("a", "textlink", "On the timeline"); tl.href = "/timeline/#" + b.id;
    acts.append(ask, read, tl);
    drawer.append(close, h, meta);
    if (b.c.length) {{
      var lab = el("p", "d-lab", b.c.length === 1 ? "In the conversation on" : "In the conversations on");
      var ul = el("ul", "d-convos");
      b.c.forEach(function (c) {{
        var li = el("li"), a = el("a", null, c[0]); a.href = "/conversations/#" + c[1];
        li.append(a, el("span", null, c[2])); ul.appendChild(li);
      }});
      drawer.append(lab, ul);
    }}
    drawer.appendChild(acts);
    place(btn.closest(".case-sec"));
    drawer.hidden = false;
    open = i;
    history.replaceState(null, "", "#" + b.id);
    if (focus) h.setAttribute("tabindex", "-1"), h.focus({{ preventScroll: true }});
    var r = drawer.getBoundingClientRect();
    if (r.bottom > innerHeight || r.top < 70) drawer.scrollIntoView({{ block: "nearest", behavior: "smooth" }});
  }}
  function hide(back) {{
    if (open === null) return;
    var btn = document.querySelector('.cspine[data-i="' + open + '"]');
    drawer.hidden = true; btn.setAttribute("aria-expanded", "false"); btn.classList.remove("out"); open = null;
    history.replaceState(null, "", location.pathname);
    if (back) btn.focus();
  }}
  spines.forEach(function (s) {{
    s.addEventListener("click", function () {{ var i = +s.getAttribute("data-i"); if (open === i) hide(false); else show(i, false); }});
  }});
  document.addEventListener("keydown", function (ev) {{ if (ev.key === "Escape" && open !== null) hide(true); }});
  document.querySelectorAll(".az-ask").forEach(function (a) {{
    a.addEventListener("click", function (ev) {{
      ev.preventDefault(); var i = +a.getAttribute("data-open");
      var btn = document.querySelector('.cspine[data-i="' + i + '"]'); show(i, true);
      btn.scrollIntoView({{ block: "center", inline: "center" }});
    }});
  }});
  addEventListener("resize", function () {{ if (open !== null) place(document.querySelector('.cspine[data-i="' + open + '"]').closest(".case-sec")); }});

  // Find: dims the spines that don't match and hides authors that don't.
  var find = document.getElementById("find"), count = document.getElementById("find-count"), idle = count.innerHTML;
  var norm = function (t) {{ return (t || "").normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").toLowerCase(); }};
  find.addEventListener("input", function () {{
    var q = norm(find.value.trim()), n = 0;
    spines.forEach(function (s) {{
      var b = DATA[+s.getAttribute("data-i")], hit = !q || norm(b.t + " " + b.a + " " + b.tr).indexOf(q) >= 0;
      s.classList.toggle("dim", !hit); if (hit) n++;
    }});
    document.querySelectorAll(".az-author").forEach(function (li) {{ li.hidden = !!q && norm(li.getAttribute("data-find")).indexOf(q) < 0; }});
    if (!q) count.innerHTML = idle;
    else count.textContent = n === 0 ? "No books match “" + find.value.trim() + "”." : n === 1 ? "1 book matches." : n + " books match.";
  }});

  // /books/#book-id opens that book.
  function fromHash() {{
    var id = location.hash.slice(1);
    DATA.forEach(function (b, i) {{ if (b.id === id) {{ document.querySelector('.cspine[data-i="' + i + '"]').scrollIntoView({{ block: "center", inline: "center" }}); show(i, false); }} }});
  }}
  addEventListener("hashchange", fromHash);
  fromHash();
}})();
</script>"""


def main():
    out = ROOT / "frontend"
    (out / "timeline").mkdir(exist_ok=True)
    (out / "conversations").mkdir(exist_ok=True)
    (out / "great-conversation").mkdir(exist_ok=True)
    (out / "books").mkdir(exist_ok=True)
    (out / "books" / "index.html").write_text(page(
        "books", "The library: 98 works · Great Western Books",
        "All 98 public-domain works the Great Western Books tutor reads, from Homer to Woolf, on a bookcase you can browse, with the translator of each and a link to its free ebook.",
        "Books", books_body()), encoding="utf-8")
    (out / "timeline" / "index.html").write_text(page(
        "timeline", "Timeline of the Great Books | Great Western Books",
        "When each of the Great Books of the Western World was written, from Homer to Virginia Woolf, with the books grouped by type: plays, poetry, novels, history, philosophy, politics and science.",
        "Timeline", timeline_body()), encoding="utf-8")
    (out / "conversations" / "index.html").write_text(page(
        "conversations", "Conversations | Great Western Books",
        "Ten big questions you can follow through the Great Books, from Plato to Woolf, with questions for the AI tutor and more recent books that carry each argument on.",
        "Conversations", conversations_body()), encoding="utf-8")
    (out / "great-conversation" / "index.html").write_text(page(
        "great-conversation", "The Great Conversation | Great Western Books",
        "What the Great Conversation is: Hutchins and Adler's idea of the Great Books as one long argument, its critics, and how this site uses it.",
        "", great_conversation_body()), encoding="utf-8")
    print("wrote books, timeline and conversation pages for", len(BOOKS), "books")


if __name__ == "__main__":
    main()
