"""
Shared page pieces used by build.py and posts.py.

phone_menu()  the Menu button shown on phones, where the desktop nav is hidden.
              A plain <details>, so it opens with no script on every page.
fill_home()   writes the store cards, fuel board, breakfast menu and coming-soon
              list into the homepage as real HTML, so search engines and AI
              crawlers can read them without running JavaScript.

index.html marks each spot with a comment like <!-- build:store-cards -->.
Only the standard library is used, because Cloudflare's build has nothing else.
"""
import re
from urllib.parse import quote

DASH = "—"   # an octane of "—" in the data means the grade has none

# Brand typefaces. build.head() puts these on every page, so no page can miss them.
FONTS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62.5..125,400..800'
    '&amp;family=Archivo+Black&amp;family=Fraunces:opsz,wght@9..144,400..700&amp;display=swap">\n')

MENU_LINKS = [
    ("#locations", "Locations"), ("#prices", "Today&rsquo;s prices"), ("#fuel", "Fuel"),
    ("#breakfast", "Breakfast"), ("#coffee", "Bo&rsquo;s Coffee"), ("#bo", "Meet Bo"),
    ("#careers", "Careers"),
]


def phone_menu(prefix="/"):
    """prefix is "/" on inner pages and "" on the homepage itself."""
    links = "".join(f'<a href="{prefix}{href}">{text}</a>' for href, text in MENU_LINKS)
    return (f'<details class="m-menu"><summary>Menu</summary>'
            f'<nav aria-label="Phone menu">{links}</nav></details>')


# ---------- homepage sections ----------

def _city(s):
    return f'{s["locality"]}, {s["region"]} {s["postal"]}'


def _grade_label(g):
    return g["name"] + ("" if g["octane"] == DASH else " " + g["octane"])


def _board_columns(n):
    """A column count that leaves no half-empty row."""
    if n <= 6:
        return n
    return next((c for c in (5, 4, 3) if n % c == 0), n if n <= 7 else 4)


def fuel_board(data):
    """Every grade sold somewhere, so the board can't advertise one nobody sells."""
    stores = data["openStores"]
    cells = []
    for key, g in data["fuelCatalog"].items():
        at = [s for s in stores if key in s.get("fuels", [])]
        if not at:
            continue
        if len(at) == 1:
            where = f'Only at #{at[0]["num"]} &middot; {at[0]["locality"]}'
        elif len(at) == len(stores):
            where = "At every Bodega"
        else:
            where = f"At {len(at)} of {len(stores)} stores"
        cls = "grade" + (" hero-grade" if g.get("hero") else "") + (f' k-{g["kind"]}' if g.get("kind") else "")
        octane = "" if g["octane"] == DASH else f'<span class="g-oct">{g["octane"]}</span>'
        cells.append(f'<div class="{cls}"><span class="g-name">{g["name"]}</span>{octane}'
                     f'<span class="g-note">{g["note"]}</span><span class="g-where">{where}</span></div>')
    return (f'<div class="board" id="fuel-board" style="--cols:{_board_columns(len(cells))}">'
            + "".join(cells) + "</div>")


def _chips(items, cls):
    return f'<ul class="{cls}">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def store_card(s, data):
    fc = data["fuelCatalog"]
    city = _city(s)
    photos = s.get("photos", [])
    # A store with no photos stays type-only rather than borrowing another store's.
    lead = next((p for p in photos if p.get("lead")), photos[0] if photos else None)
    thumb = (f'<span class="loc-thumb"><img src="/assets/photos/{lead["f"]}-800.jpg" alt="{lead["alt"]}" '
             f'width="800" height="450" loading="lazy" decoding="async"></span>') if lead else ""

    if s.get("open24"):
        hours = "Open 24 hours"
    elif s.get("hours"):
        hours = "<br>".join(f"{d} {t}" for d, t in s["hours"])
    else:
        hours = "Open daily"
    lines = [s["street"], city, f'<b class="hrs">{hours}</b>']
    if s.get("breakfast"):
        lines.append("Breakfast " + s.get("breakfastHours", data["breakfastHours"]))
    if s.get("lunchHours"):
        lines.append("Lunch " + s["lunchHours"])
    if s.get("phone"):
        lines.append(f'<a class="tel" href="tel:{re.sub(r"[^0-9]", "", s["phone"])}">{s["phone"]}</a>')

    def block(label, items):
        return (f'<div class="amen"><span class="label">{label}</span>{_chips(items, "amen-chips")}</div>'
                if items else "")

    fuels = "".join(
        f'<li class="k-{fc[k]["kind"]}">{_grade_label(fc[k])}</li>' if fc[k].get("kind")
        else f"<li>{_grade_label(fc[k])}</li>"
        for k in s.get("fuels", []) if k in fc)
    directions = "https://www.google.com/maps/search/?api=1&amp;query=" + quote(f'{s["street"]}, {city}')
    return f'''<article class="loc">{thumb}
<span class="loc-num">#{s["num"]}</span>
<h3><a class="loc-link" href="/{s["slug"]}/" aria-label="Bodega #{s["num"]} in {city}">{city}</a></h3>
<address>{"<br>".join(lines)}</address>
{_chips(s.get("tags", []), "tags")}
{block("Inside the store", [t["name"] for t in s.get("tenants", [])])}
{block("For drivers", s.get("amenities", []))}
<div class="fuels"><span class="label">Fuel here</span><ul class="fuel-chips">{fuels}</ul></div>
<div class="loc-actions"><a class="btn btn-primary" href="/{s["slug"]}/" aria-label="Store details for Bodega #{s["num"]}">Store details</a>
<a class="btn" target="_blank" rel="noopener" href="{directions}" aria-label="Directions to Bodega #{s["num"]}">Directions</a></div>
</article>'''


def _menu_item(m):
    num = f'<span class="item-num">{m["n"]}</span>' if m["n"] else ""
    cal = f'<span class="item-cal">{m["cal"]}</span>' if m["cal"] else ""
    desc = f'<p class="item-desc">{m["desc"]}</p>' if m["desc"] else ""
    choice = (f'<div class="choice"><span class="label">Choice of</span>'
              f'<ul>{"".join(f"<li>{c}</li>" for c in m["choice"])}</ul></div>') if m["choice"] else ""
    return (f'<div class="item"><div class="item-top">{num}<h3 class="item-name">{m["name"]}</h3>{cal}</div>'
            f'{desc}{choice}</div>')


def breakfast_menu(data):
    mains = [m for m in data["menu"] if not m.get("side")]
    sides = [m for m in data["menu"] if m.get("side")]
    half = (len(mains) + 1) // 2
    right = "".join(map(_menu_item, mains[half:]))
    if sides:
        right += ('<div style="margin-top:2rem"><span class="label" style="display:block;border-bottom:1px solid '
                  'var(--rule);padding-bottom:.5rem;margin-bottom:.4rem">Sides &amp; Coffee</span>'
                  + "".join(map(_menu_item, sides)) + "</div>")
    return f'<div>{"".join(map(_menu_item, mains[:half]))}</div><div>{right}</div>'


def breakfast_where(data):
    """Stores can have their own breakfast hours, so group them by hours."""
    groups = {}
    for s in data["openStores"]:
        if s.get("breakfast"):
            groups.setdefault(s.get("breakfastHours", data["breakfastHours"]), []).append(
                f'#{s["num"]} {s["locality"]}')
    out = []
    for hours, names in groups.items():
        who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        out.append(f"<strong>{who}:</strong> {hours}" + ("." if re.search("Mon|Sat|Sun", hours) else " daily."))
    return "<br>".join(out)


def fill_home(body, data):
    parts = {
        "phone-menu": phone_menu(""),
        "fuel-board": fuel_board(data),
        "breakfast-where": breakfast_where(data),
        "breakfast-menu": breakfast_menu(data),
        "store-cards": "".join(store_card(s, data) for s in data["openStores"]),
        "coming-soon": "".join(f'<div class="soon"><b>#{s["num"]}</b><span>{s["city"]}</span></div>'
                               for s in data["soonStores"]),
    }
    for name, markup in parts.items():
        token = f"<!-- build:{name} -->"
        if body.count(token) != 1:
            raise SystemExit(f"build: index.html needs exactly one {token}")
        body = body.replace(token, markup)
    return body


# Line icons for the truck strip. Decorative: the words beside them carry the facts.
_TRUCK_ICONS = {
    "parking": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9.5 17V7H13a3 3 0 0 1 0 6H9.5"/>',
    "lanes": '<path d="M4 21V5a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v16M2.5 21h13M7 7h4v4H7z"/>'
             '<path d="M14 12h1.5a1.5 1.5 0 0 1 1.5 1.5V17a1.75 1.75 0 0 0 3.5 0V9L17 5.5"/>',
    "def": '<path d="M12 3s6.5 7 6.5 11.5a6.5 6.5 0 0 1-13 0C5.5 10 12 3 12 3z"/>',
    "showers": '<path d="M5 21V6.5a3.5 3.5 0 0 1 7 0V8M7.5 11.5a4.5 4.5 0 0 1 9 0z"/>'
               '<path d="M9 15v1.5M12 15v1.5M15 15v1.5M9 19v1.5M12 19v1.5M15 19v1.5"/>',
}

TRUCK_CSS = (
    ".trucks{padding:0 0 clamp(2rem,5vw,3rem)}"
    ".trucks h2{font-size:var(--step-2);margin-bottom:1rem}"
    ".truck-facts{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(4,1fr);"
    "border-top:2px solid;border-bottom:2px solid}"
    ".truck-facts li{display:flex;align-items:center;gap:.9rem;padding:1.1rem .9rem 1.1rem 0;min-width:0}"
    ".truck-facts svg{width:40px;height:40px;flex:none;fill:none;stroke:currentColor;stroke-width:1.6;"
    "stroke-linecap:round;stroke-linejoin:round}"
    ".truck-facts b{display:block;font-size:1.7rem;line-height:1.05;font-weight:800}"
    ".truck-facts span{display:block;line-height:1.3}"
    ".truck-notes{margin:1rem 0 0;line-height:1.6}"
    "@media (max-width:900px){.truck-facts{grid-template-columns:1fr 1fr}"
    ".truck-facts li:nth-child(n+3){border-top:1px solid var(--rule)}}"
    "@media (max-width:420px){.truck-facts li{gap:.65rem}.truck-facts svg{width:32px;height:32px}}")


def truck_strip(store):
    """Fixed truck facts near the top of a truck stop's page.

    Only facts that don't change by the hour belong here. Rahil ruled out live
    parking: there is no way to keep the count accurate."""
    d = store.get("driver")
    if not d:
        return ""
    facts = [("parking", d["parking"], "truck spaces, " + d["parkingNote"].replace(" ", "&nbsp;")),
             ("lanes", d["dieselLanes"], "high-flow diesel lanes"),
             ("def", "DEF", d["def"].replace("Bulk DEF ", "", 1)),
             ("showers", d["showers"], "showers")]
    items = "".join(
        f'<li><svg viewBox="0 0 24 24" aria-hidden="true">{_TRUCK_ICONS[icon]}</svg>'
        f'<div><b>{big}</b> <span>{words}</span></div></li>' for icon, big, words in facts)
    return ('<section class="trucks" aria-labelledby="trucks-h"><div class="wrap">'
            '<h2 class="display" id="trucks-h">For truckers</h2>'
            f'<ul class="truck-facts">{items}</ul>'
            f'<p class="truck-notes"><strong>Fleet cards:</strong> {d["cards"]}.<br>'
            f'<strong>Showers:</strong> {d["shower"]}.</p></div></section>')


A11Y_UPDATED = "December 12, 2026"


def accessibility_main(email):
    """The accessibility statement. Keep it true: change the date only after retesting."""
    return f'''<main id="main" tabindex="-1"><section class="sec"><div class="wrap legal" style="max-width:72ch;padding-top:clamp(5rem,9vw,7rem)">
<p class="label">Last updated {A11Y_UPDATED}</p>
<h1 class="display" style="font-size:var(--step-3);margin:.4rem 0 1.2rem">Accessibility</h1>
<p class="lede">We want everyone to be able to use this website, including people who use a screen reader,
a keyboard or larger text.</p>

<h2>Our goal</h2>
<p>We aim to meet the Web Content Accessibility Guidelines (WCAG) 2.1, Level AA. We last checked the site on
{A11Y_UPDATED}, with an automated checker and by hand.</p>

<h2>Maps</h2>
<p>The maps on this site come from Google and OpenStreetMap, and we don&rsquo;t control how they work. You
don&rsquo;t need them: every store&rsquo;s address, hours and phone number, if it has one, are written out in our
<a href="/#locations">list of stores</a>.</p>

<h2>Tell us about a problem</h2>
<p>If something on this site doesn&rsquo;t work for you, email {email}. Tell us which page you were on and what
went wrong. If you need information from the site in another form, ask and we will help you get it.</p>
</div></section></main>'''
