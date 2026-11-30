"""Build the Timeline and Great Conversation pages from tools/books.json and tools/conversation.py.

Run from the repository root:  python3 tools/build_explore.py
It writes frontend/timeline/, frontend/conversations/ and frontend/great-conversation/.
books.json holds one entry per UK-cleared work: dates are approximate dates of
writing or first publication, and "form" is the type used for grouping.
"""
import html, json, pathlib, sys
from urllib.parse import quote

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from conversation import CONVERSATIONS, EXCHANGES, FURTHER  # noqa: E402
import math  # noqa: E402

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
def book_li(b, show_form=True):
    tr = f'<span class="tr">tr. {e(b["translators"])}</span>' if b["translators"] else ""
    form = f'<span class="tag">{e(FORM_LABEL[b["form"]])}</span>' if show_form else ""
    return (f'<li class="tl-item" id="{e(b["id"])}" data-form="{b["form"]}">'
            f'<span class="tl-when">{e(b["when"])}</span>'
            f'<div class="tl-body">{form}<h3><a href="{e(b["url"])}" rel="noopener">{e(b["title"])}</a></h3>'
            f'<p class="tl-author">{e(short_author(b))}</p>{tr}</div></li>')


def timeline_body():
    lo, hi = -800, 1950
    dots = []
    for b in BOOKS:
        pct = (b["year"] - lo) / (hi - lo) * 100
        dots.append(f'<a class="strip-dot" data-form="{b["form"]}" href="#{e(b["id"])}" style="left:{pct:.2f}%" '
                    f'title="{e(b["title"])}, {e(b["when"])}" aria-label="{e(b["title"])}, {e(b["when"])}"></a>')
    ticks = "".join(f'<span class="strip-tick" style="left:{(y - lo) / (hi - lo) * 100:.2f}%">{lab}</span>'
                    for y, lab in [(-750, "750 BC"), (-400, "400 BC"), (0, "AD 1"), (500, "500"), (1000, "1000"), (1500, "1500"), (1900, "1900")])

    chips = ['<button type="button" class="chip" data-filter="all" aria-pressed="true">All types</button>']
    for f, l, _ in FORMS:
        n = sum(b["form"] == f for b in BOOKS)
        chips.append(f'<button type="button" class="chip" data-filter="{f}" aria-pressed="false">{e(l)} <span>{n}</span></button>')

    eras = []
    for label, a, z in ERAS:
        books = [b for b in BOOKS if a <= b["year"] <= z]
        if not books:
            continue
        items, shakes = [], [b for b in books if b["id"].startswith("william-shakespeare")]
        placed = False
        for b in books:
            if b["id"].startswith("william-shakespeare"):
                if not placed:  # one grouped entry for Shakespeare's 38 works
                    placed = True
                    inner = "".join(book_li(s) for s in shakes)
                    items.append(f'<li class="tl-item tl-group" data-form="drama poetry"><span class="tl-when">c. 1590–1613</span>'
                                 f'<div class="tl-body"><span class="tag">Plays and poetry</span><h3>William Shakespeare</h3>'
                                 f'<p class="tl-author">37 plays and the Sonnets, in the approximate order he wrote them</p>'
                                 f'<details><summary>Show all 38</summary><ol class="tl tl-inner">{inner}</ol></details></div></li>')
                continue
            items.append(book_li(b))
        eras.append(f'<section class="tl-era" aria-labelledby="era-{a}"><p class="label" id="era-{a}">{e(label)}</p>'
                    f'<ol class="tl">{"".join(items)}</ol></section>')

    groups = []
    for f, l, d in FORMS:
        bs = [b for b in BOOKS if b["form"] == f]
        lis = "".join(f'<li><a href="#{e(b["id"])}" data-jump>{e(b["title"])}</a> <span class="by">{e(short_author(b))}, {e(b["when"])}</span></li>' for b in bs)
        groups.append(f'<div class="card type-card" id="type-{f}"><p class="tag">{len(bs)} works</p><h3>{e(l)}</h3>'
                      f'<p>{e(d)}.</p><ul class="type-list">{lis}</ul></div>')

    return f"""<div class="container">
  <div class="hero hero-tight">
    <p class="kicker">Timeline</p>
    <h1>Two and a half thousand years of books</h1>
    <p class="lede">Every work in the library, placed by when it was written or first published. Ancient dates are scholars' estimates, and some books came out over many years.</p>
  </div>

  <section aria-labelledby="span-h">
    <p class="label" id="span-h">The whole span at a glance</p>
    <div class="strip" role="group" aria-label="Each dot is one book, placed on a scale from 800 BC to 1950">{''.join(dots)}{ticks}</div>
    <p class="note">Notice the gap: almost nothing survives in this collection between Augustine (AD 426) and Dante (around 1320), then the books crowd together after the printing press.</p>
  </section>

  <section aria-labelledby="tl-h">
    <div class="section-head"><div><p class="label">Filter by type</p><h2 id="tl-h">In order of writing</h2></div><a class="textlink" href="#by-type">Group by type ↓</a></div>
    <div class="chips" role="group" aria-label="Filter the timeline by type">{''.join(chips)}</div>
    <p class="note" id="tl-count" aria-live="polite"></p>
    {''.join(eras)}
  </section>

  <section id="by-type" aria-labelledby="type-h">
    <div class="section-head"><div><p class="label">By type</p><h2 id="type-h">Plays, poems, philosophy and more</h2></div><a class="textlink" href="/conversations/">Group by question →</a></div>
    <div class="types">{''.join(groups)}</div>
  </section>
</div>
<script>
(function () {{
  var chips = document.querySelectorAll(".chip"), items = document.querySelectorAll(".tl-era > .tl > .tl-item"),
      dots = document.querySelectorAll(".strip-dot"), count = document.getElementById("tl-count");
  function apply(f) {{
    var shown = 0;
    items.forEach(function (li) {{
      var on = f === "all" || (" " + li.getAttribute("data-form") + " ").indexOf(" " + f + " ") >= 0;
      li.hidden = !on;
      if (on) shown += li.classList.contains("tl-group") ? 0 : 1;
    }});
    document.querySelectorAll(".tl-inner > .tl-item").forEach(function (li) {{
      var on = f === "all" || li.getAttribute("data-form") === f;
      li.hidden = !on; if (on) shown++;
    }});
    document.querySelectorAll(".tl-era").forEach(function (s) {{
      s.hidden = !s.querySelector(".tl-era > .tl > .tl-item:not([hidden])");
    }});
    dots.forEach(function (d) {{ d.classList.toggle("dim", f !== "all" && d.getAttribute("data-form") !== f); }});
    chips.forEach(function (c) {{ c.setAttribute("aria-pressed", c.getAttribute("data-filter") === f ? "true" : "false"); }});
    count.textContent = f === "all" ? "" : "Showing " + shown + " works.";
  }}
  chips.forEach(function (c) {{ c.addEventListener("click", function () {{ apply(c.getAttribute("data-filter")); }}); }});
  // Jumping to a book clears the filter and opens Shakespeare's list if needed.
  function reveal(id) {{
    var el = document.getElementById(id); if (!el) return;
    if (el.hidden) apply("all");
    var d = el.closest("details"); if (d) d.open = true;
    el.classList.add("flash"); setTimeout(function () {{ el.classList.remove("flash"); }}, 1600);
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
    <p class="kicker">About the idea</p>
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


def main():
    out = ROOT / "frontend"
    (out / "timeline").mkdir(exist_ok=True)
    (out / "conversations").mkdir(exist_ok=True)
    (out / "great-conversation").mkdir(exist_ok=True)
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
    print("wrote timeline and conversation pages for", len(BOOKS), "books")


if __name__ == "__main__":
    main()
