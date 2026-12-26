"""
Guides: long-form SEO pages built from posts/*.md.

Each post is a Markdown file with a small front-matter block:

    ---
    title: Ethanol-Free Gas for Boats: What Lake Livingston Boaters Should Know
    description: One or two sentences, ~150 characters, for Google's snippet.
    date: 2026-12-09
    slug: ethanol-free-gas-for-boats          (optional; defaults to the filename)
    stores: 1                                  (optional; store numbers, comma-separated)
    draft: true                                (drafts are skipped unless --drafts)
    source: what transcript this came from    (internal note, never rendered)
    ---

    Body in plain Markdown: ## and ### headings, paragraphs, - and 1. lists,
    **bold**, *italic*, [links](/ethanol-free-gas/).

A section headed "## Questions" (or "## FAQ") whose entries are ### headings
followed by an answer becomes FAQPage structured data as well as visible Q&A.

Published posts get /guides/<slug>/, a /guides/ index, and sitemap entries.
Only the standard library is used, because Cloudflare's build has nothing else.
"""
import html, json, re
from pathlib import Path

import layout

GUIDES = "guides"


# ---------- reading ----------

def _front_matter(text, name):
    m = re.match(r"---\s*\n(.*?)\n---\s*\n", text, re.S)
    if not m:
        raise SystemExit(f"posts: {name} has no front matter (--- block)")
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()
    return meta, text[m.end():]


def load_posts(root: Path, include_drafts=False):
    posts = []
    for p in sorted((root / "posts").glob("*.md")):
        if p.name.lower() == "readme.md":
            continue
        meta, body = _front_matter(p.read_text(encoding="utf-8"), p.name)
        for k in ("title", "description", "date"):
            if not meta.get(k):
                raise SystemExit(f"posts: {p.name} is missing '{k}'")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", meta["date"]):
            raise SystemExit(f"posts: {p.name} date must be YYYY-MM-DD")
        draft = meta.get("draft", "").lower() in ("true", "yes", "1")
        if draft and not include_drafts:
            continue
        slug = meta.get("slug") or p.stem
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug):
            raise SystemExit(f"posts: {p.name} slug '{slug}' must be lowercase-words-with-dashes")
        posts.append({
            "title": meta["title"], "description": meta["description"], "date": meta["date"],
            "slug": slug, "draft": draft, "body": body,
            "stores": [s.strip().lstrip("#") for s in meta.get("stores", "").split(",") if s.strip()],
        })
    slugs = [p["slug"] for p in posts]
    dupes = {s for s in slugs if slugs.count(s) > 1}
    if dupes:
        raise SystemExit(f"posts: duplicate slug(s): {', '.join(sorted(dupes))}")
    return sorted(posts, key=lambda p: p["date"], reverse=True)


# ---------- tiny Markdown ----------

def _inline(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)",
               lambda m: f'<a href="{html.escape(m.group(2))}"'
               + ('' if m.group(2).startswith("/") else ' rel="noopener"') + f'>{m.group(1)}</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    return t


def markdown(md):
    """Markdown -> (html, faq pairs). The page owns <h1>, so # is rendered as <h2>."""
    out, faq = [], []
    para, lst, lst_tag = [], [], None
    in_faq, q = False, None

    def flush():
        nonlocal para, lst, lst_tag, q
        if para:
            text = " ".join(para)
            out.append(f"<p>{_inline(text)}</p>")
            if in_faq and q:
                faq.append((q, text))
                q = None
            para = []
        if lst:
            out.append(f"<{lst_tag}>" + "".join(f"<li>{_inline(i)}</li>" for i in lst) + f"</{lst_tag}>")
            lst, lst_tag = [], None

    for raw in md.splitlines():
        line = raw.rstrip()
        h = re.match(r"(#{1,3})\s+(.*)", line)
        ul = re.match(r"\s*[-*]\s+(.*)", line)
        ol = re.match(r"\s*\d+[.)]\s+(.*)", line)
        if h:
            flush()
            md_level = len(h.group(1))
            level = min(max(md_level, 2), 4)   # page owns <h1>; # and ## both become <h2>
            text = h.group(2).strip()
            if md_level <= 2:
                in_faq = text.lower() in ("questions", "faq", "faqs", "frequently asked questions")
            if in_faq and md_level == 3:
                q = text
            slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
            out.append(f'<h{level} id="{slug}">{_inline(text)}</h{level}>')
        elif ul or ol:
            tag = "ul" if ul else "ol"
            if para or (lst and lst_tag != tag):
                flush()
            lst_tag = tag
            lst.append((ul or ol).group(1))
        elif not line.strip():
            flush()
        else:
            if lst:
                flush()
            para.append(line.strip())
    flush()
    return "\n".join(out), faq


# ---------- pages ----------

def _plain(t):
    return html.unescape(re.sub(r"<[^>]+>", "", t)).strip()


def _nice_date(d):
    y, m, dd = d.split("-")
    months = ["January", "February", "March", "April", "May", "June", "July",
              "August", "September", "October", "November", "December"]
    return f"{months[int(m) - 1]} {int(dd)}, {y}"


TOPBAR = f'''<div class="topbar"><header class="site-head"><div class="wrap head-in">
<a href="/" aria-label="Bodega home"><img src="/assets/lockup.png" alt="Bodega" width="172" height="60"></a>
<nav class="nav" aria-label="Main"><a href="/#fuel">Fuel</a><a href="/#locations">All locations</a><a href="/guides/">Guides</a></nav>
{layout.phone_menu()}
</div></header><div class="stripe" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div></div>'''

POST_CSS = (".post{max-width:70ch}.post h2{font-size:var(--step-2);margin:2.4rem 0 .8rem;line-height:1.15}"
            ".post h3{font-size:var(--step-1,1.25rem);margin:1.6rem 0 .5rem}"
            ".post p,.post li{line-height:1.65}.post ul,.post ol{padding-left:1.3rem}"
            ".post li{margin:.3rem 0}.post a{text-decoration:underline;text-underline-offset:.18em}"
            ".post-meta{opacity:.75;margin:.6rem 0 0}.guide-list{list-style:none;padding:0;max-width:70ch}"
            ".guide-list li{padding:1.3rem 0;border-top:1px solid rgba(0,0,0,.12)}"
            ".guide-list h2{font-size:var(--step-1,1.3rem);margin:0 0 .35rem}"
            ".guide-list p{margin:.2rem 0;line-height:1.55}")


def _footer(brand, email):
    return f'''<div class="stripe" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>
<footer class="site-foot"><div class="wrap">
<p><a href="/guides/">&larr; All guides</a> &middot; <a href="/">All {brand} locations</a></p>
<p>{brand} Investments LLC &middot; Texas &middot; <a href="mailto:{email}">{email}</a> &middot; <a href="/privacy/">Privacy</a> &middot; <a href="/accessibility/">Accessibility</a></p>
</div></footer>'''


def post_page(post, data, css, head, origin, brand, email):
    canonical = f"{origin}/{GUIDES}/{post['slug']}/"
    body_html, faq = markdown(post["body"])
    by_num = {s["num"]: s for s in data["openStores"]}
    stores = [by_num[n] for n in post["stores"] if n in by_num]
    unknown = [n for n in post["stores"] if n not in by_num]
    if unknown:
        raise SystemExit(f"posts: {post['slug']} names store(s) that aren't open: {', '.join(unknown)}")

    article = {
        "@context": "https://schema.org", "@type": "Article", "@id": canonical + "#article",
        "mainEntityOfPage": canonical, "headline": post["title"][:110],
        "description": post["description"], "datePublished": post["date"], "dateModified": post["date"],
        "author": {"@id": origin + "/#org"}, "publisher": {"@id": origin + "/#org"},
        "image": origin + "/assets/bo.png",
    }
    if stores:
        article["about"] = [{"@id": f"{origin}/{s['slug']}/#store"} for s in stores]
    schema = f'<script type="application/ld+json">{json.dumps(article)}</script>'
    schema += '<script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": brand, "item": origin + "/"},
            {"@type": "ListItem", "position": 2, "name": "Guides", "item": f"{origin}/{GUIDES}/"},
            {"@type": "ListItem", "position": 3, "name": post["title"], "item": canonical}]}) + '</script>'
    if faq:
        schema += '<script type="application/ld+json">' + json.dumps({
            "@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": _plain(q),
                            "acceptedAnswer": {"@type": "Answer", "text": _plain(a)}} for q, a in faq]}) + '</script>'

    store_html = ""
    if stores:
        cards = "".join(
            f'<li><a href="/{s["slug"]}/"><strong>{brand} #{s["num"]}</strong></a> &mdash; '
            f'{s["street"]}, {s["locality"]}, {s["region"]}</li>' for s in stores)
        store_html = (f'<h2 id="where">Where to find us</h2><ul>{cards}</ul>')

    noindex = '<meta name="robots" content="noindex">\n' if post["draft"] else ""
    body = f'''{TOPBAR}
<main id="main" tabindex="-1"><section class="hero"><div class="wrap hero-in" style="padding-top:clamp(7rem,13vw,9rem)">
<p class="label"><a href="/guides/">Guides</a></p>
<h1 class="shout" style="font-size:var(--step-3)">{html.escape(post["title"])}</h1>
<p class="post-meta">{"DRAFT &middot; " if post["draft"] else ""}<time datetime="{post["date"]}">{_nice_date(post["date"])}</time></p>
</div></section>
<section class="sec" style="padding-top:1.2rem"><div class="wrap"><article class="post">
{body_html}
{store_html}
</article></div></section></main>
{_footer(brand, email)}'''
    # Link previews show the first named store's own photo, if it has one.
    photos = stores[0].get("photos", []) if stores else []
    photo = next((p for p in photos if p.get("lead")), photos[0] if photos else None)
    return (head(post["title"] + f" | {brand}", post["description"], canonical,
                 f"{noindex}<style>{css}{POST_CSS}</style>\n{schema}", photo)
            .replace('content="website"', 'content="article"', 1)
            + body + "\n</body>\n</html>\n")


def index_page(posts, css, head, origin, brand, email):
    canonical = f"{origin}/{GUIDES}/"
    items = "".join(
        f'<li><h2><a href="/{GUIDES}/{p["slug"]}/">{html.escape(p["title"])}</a></h2>'
        f'<p>{html.escape(p["description"])}</p>'
        f'<p class="post-meta"><time datetime="{p["date"]}">{_nice_date(p["date"])}</time>'
        f'{" &middot; DRAFT" if p["draft"] else ""}</p></li>' for p in posts)
    body = f'''{TOPBAR}
<main id="main" tabindex="-1"><section class="hero"><div class="wrap hero-in" style="padding-top:clamp(7rem,13vw,9rem)">
<p class="label">{brand} guides</p>
<h1 class="shout" style="font-size:var(--step-3)">Fuel, food &amp; the road</h1>
<p class="lede">Straight answers from the people who run {brand} stores across Texas.</p>
</div></section>
<section class="sec"><div class="wrap"><ul class="guide-list">{items}</ul></div></section></main>
{_footer(brand, email)}'''
    return (head(f"Guides | {brand}", f"Guides and straight answers from {brand} gas stations in Texas: "
                 "fuel, food, trucking and the road.", canonical, f"<style>{css}{POST_CSS}</style>")
            + body + "\n</body>\n</html>\n")


def write(dist: Path, posts, data, css, head, origin, brand, email):
    """Writes the guide pages; returns their URLs for the sitemap."""
    if not posts:
        return []
    (dist / GUIDES).mkdir()
    (dist / GUIDES / "index.html").write_text(
        index_page(posts, css, head, origin, brand, email), encoding="utf-8")
    urls = [f"{origin}/{GUIDES}/"]
    for p in posts:
        d = dist / GUIDES / p["slug"]
        d.mkdir()
        (d / "index.html").write_text(post_page(p, data, css, head, origin, brand, email), encoding="utf-8")
        if not p["draft"]:
            urls.append(f"{origin}/{GUIDES}/{p['slug']}/")
    return urls
