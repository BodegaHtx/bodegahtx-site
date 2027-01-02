#!/usr/bin/env python3
"""
Bodega site build.

index.html is the single source of truth. Its content lives in the
<script type="application/json" id="bodega-data"> block, which this script
also reads - so the homepage, the per-location pages, the structured data
and the sitemap can never disagree with each other.

Produces dist/:
  index.html                 the homepage, as a standards-mode document
  <slug>/index.html          one page per open store, targeting its own city
  sitemap.xml, robots.txt
  assets/

Why per-location pages: a single page listing six stores competes with
itself. Google ranks a page about Livingston for "gas station Livingston"
far more readily than a page about six Texas towns.

    python3 build.py            build dist/
    python3 build.py --serve    build, then serve dist/ on :8000
    python3 build.py --drafts   also build draft guides (posts/*.md with draft: true)

Guides (/guides/<slug>/) come from posts/*.md; see posts.py.
"""
import html, json, re, shutil, sys
from pathlib import Path

import layout
import posts as guides

ROOT   = Path(__file__).resolve().parent
SRC    = ROOT / "index.html"
DIST   = ROOT / "dist"
PORT   = 8000
ORIGIN = "https://bodegahtx.com"
BRAND  = "Bodega"

# Header for every page except the homepage, which has its own in index.html.
TOPBAR = f'''<div class="topbar"><header class="site-head"><div class="wrap head-in">
<a href="/" aria-label="Bodega home"><img src="/assets/lockup.png" alt="Bodega" width="172" height="60"></a>
<nav class="nav" aria-label="Main"><a href="/#fuel">Fuel</a><a href="/#breakfast">Breakfast</a><a href="/#locations">All locations</a></nav>
{layout.phone_menu()}
</div></header><div class="stripe" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div></div>'''

def clean(t: str) -> str:
    """HTML entities -> plain text, for <meta> and JSON-LD."""
    return html.unescape(re.sub(r"<[^>]+>", "", t)).strip()

def read_source():
    s = SRC.read_text(encoding="utf-8")
    m = re.search(r'<script type="application/json" id="bodega-data">(.*?)</script>', s, re.S)
    if not m:
        raise SystemExit("build: could not find the bodega-data JSON block in index.html")
    return s, json.loads(m.group(1))

def lead_photo(store):
    """The store's own lead photo, or None. Never another store's picture."""
    photos = store.get("photos", [])
    return next((p for p in photos if p.get("lead")), photos[0] if photos else None)

def store_image(store):
    """Absolute URL for this store's GasStation image: its lead photo, else Bo."""
    photo = lead_photo(store)
    if photo:
        return f"{ORIGIN}/assets/photos/{photo['f']}.jpg"
    return f"{ORIGIN}/assets/bo.png"

def share_tags(photo):
    """The picture shown when a link is texted or posted: a store photo if we have one, else Bo."""
    if not photo:
        return (f'<meta property="og:image" content="{ORIGIN}/assets/bo.png">\n'
                '<meta name="twitter:card" content="summary">\n')
    return (f'<meta property="og:image" content="{ORIGIN}/assets/photos/{photo["f"]}.jpg">\n'
            '<meta property="og:image:width" content="1400">\n<meta property="og:image:height" content="787">\n'
            f'<meta property="og:image:alt" content="{html.escape(photo["alt"])}">\n'
            '<meta name="twitter:card" content="summary_large_image">\n')

def head(title, desc, canonical, extra="", photo=None):
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{html.escape(title)}</title>\n'
        f'<meta name="description" content="{html.escape(desc)}">\n'
        f'<link rel="canonical" href="{canonical}">\n'
        '<meta name="theme-color" content="#F5EEE0">\n'
        # Bo favicon - what Google shows in the circle beside search results.
        # Google wants a square that's a multiple of 48px.
        '<link rel="icon" href="/favicon.ico" sizes="any">\n'
        '<link rel="icon" type="image/png" sizes="48x48" href="/assets/favicon-48.png">\n'
        '<link rel="icon" type="image/png" sizes="192x192" href="/assets/favicon-192.png">\n'
        '<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">\n'
        # Google Search Console ownership. Removing it un-verifies the property.
        '<meta name="google-site-verification" content="0EZfFCBNcTX2xMkxhFquPEHuDHkV7Iwgs5e_2zuZuho">\n'
        f'<meta property="og:type" content="website">\n'
        f'<meta property="og:site_name" content="{BRAND}">\n'
        f'<meta property="og:title" content="{html.escape(title)}">\n'
        f'<meta property="og:description" content="{html.escape(desc)}">\n'
        f'<meta property="og:url" content="{canonical}">\n'
        + share_tags(photo) + layout.FONTS + extra + '\n</head>\n<body>\n'
        # First thing a keyboard reaches on every page; hidden until focused.
        '<a class="skip-link" href="#main">Skip to main content</a>\n'
    )

def hours_text(store):
    if store.get("open24"):
        return "Open 24 hours"
    if store.get("hours"):
        return "<br>".join(f"{d} {t}" for d, t in store["hours"])
    return "Open daily"

def hours_spec(store):
    if store.get("hoursSpec"):
        return [{
            "@type": "OpeningHoursSpecification",
            "dayOfWeek": h["days"], "opens": h["opens"], "closes": h["closes"],
        } for h in store["hoursSpec"]]
    if not store.get("open24"):
        return []
    return [{
        "@type": "OpeningHoursSpecification",
        "dayOfWeek": ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"],
        "opens": "00:00", "closes": "23:59",
    }]

def store_schema(store, fuel_catalog, breakfast_hours):
    """One GasStation record. This is what feeds Google's local understanding."""
    feats = list(store.get("amenities", [])) + [clean(t) for t in store.get("tags", [])]
    # Tenant names are HTML in the store data. Schema text must be plain, or a
    # tag and its matching tenant become two different amenity strings.
    feats += [clean(t["name"]) for t in store.get("tenants", [])]
    feats += [fuel_catalog[k]["name"] for k in store.get("fuels", []) if k in fuel_catalog]
    if store.get("breakfast"):
        feats.append("Breakfast " + clean(store.get("breakfastHours", breakfast_hours)))
    if store.get("lunchHours"):
        feats.append("Lunch " + clean(store["lunchHours"]))
    node = {
        "@context": "https://schema.org",
        "@type": "GasStation",
        "@id": f"{ORIGIN}/{store['slug']}/#store",
        "name": f"{BRAND} #{store['num']}",
        "url": f"{ORIGIN}/{store['slug']}/",
        "image": store_image(store),
        "priceRange": "$",
        "address": {
            "@type": "PostalAddress",
            "streetAddress": store["street"],
            "addressLocality": store["locality"],
            "addressRegion": store["region"],
            "postalCode": store["postal"],
            "addressCountry": "US",
        },
        "parentOrganization": {"@type": "Organization", "name": BRAND, "url": ORIGIN + "/"},
        "amenityFeature": [
            {"@type": "LocationFeatureSpecification", "name": f, "value": True}
            for f in dict.fromkeys(feats)
        ],
    }
    if store.get("lat") is not None and store.get("lng") is not None:
        node["geo"] = {"@type": "GeoCoordinates", "latitude": store["lat"], "longitude": store["lng"]}
    if store.get("mapsPlaceId"):
        # Ties this page to the store's verified Google Maps listing.
        gmaps = "https://www.google.com/maps/place/?q=place_id:" + store["mapsPlaceId"]
        node["hasMap"] = gmaps
        node["sameAs"] = [gmaps]
    if store.get("phone"):
        node["telephone"] = store["phone"]
    if store.get("fuelBrand"):
        # Branded fuel (e.g. Valero) sold at a Bodega store - say so plainly.
        node["brand"] = {"@type": "Brand", "name": store["fuelBrand"]}
        node["alternateName"] = f"{BRAND} #{store['num']} {store['fuelBrand']}"
    spec = hours_spec(store)
    if spec:
        node["openingHoursSpecification"] = spec
    return node

def location_page(store, data, css):
    fc = data["fuelCatalog"]
    city = f"{store['locality']}, {store['region']}"
    is_truckstop = any(k in store.get("fuels", []) for k in ("tdiesel", "defbulk"))
    kind = "Gas Station &amp; Truck Stop" if is_truckstop else "Gas Station"
    title = store.get("seoTitle") or f"{BRAND} #{store['num']} — {clean(kind)} in {city}"
    desc = clean(store.get("seoDesc") or store["blurb"])
    h1 = store.get("h1") or f"{kind} in {store['locality']}"
    canonical = f"{ORIGIN}/{store['slug']}/"
    schema = f'<script type="application/ld+json">{json.dumps(store_schema(store, fc, data["breakfastHours"]))}</script>'

    # Driver questions, answered plainly. Same Q&A goes out as FAQPage data.
    faq = store.get("faq", [])
    if faq:
        schema += '<script type="application/ld+json">' + json.dumps({
            "@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": clean(q),
                            "acceptedAnswer": {"@type": "Answer", "text": clean(a)}} for q, a in faq],
        }) + '</script>'
        faq_html = (
            '<section class="sec" style="padding-top:0"><div class="wrap">'
            '<h2 class="display" style="font-size:var(--step-2);margin-bottom:1rem">Driver questions</h2>'
            '<dl class="faq">' + "".join(f"<dt>{q}</dt><dd>{a}</dd>" for q, a in faq) + '</dl></div></section>')
    else:
        faq_html = ""

    def fuel_li(k):
        g = fc[k]
        cls = f' class="k-{g["kind"]}"' if g.get("kind") else ""
        oct_ = (" " + g["octane"]) if g["octane"] != "\u2014" else ""
        label = g["name"] + oct_
        if k == NE_KEY:
            label = f'<a href="/{NE_SLUG}/">{label}</a>'
        return "<li" + cls + ">" + label + "</li>"
    fuels = "".join(fuel_li(k) for k in store.get("fuels", []) if k in fc)
    tags = "".join(f"<li>{t}</li>" for t in store.get("tags", []))
    amen = "".join(f'<li class="amen">{a}</li>' for a in store.get("amenities", []))
    addr_q = re.sub(r"\s+", "+", f"{store['street']}, {city} {store['postal']}")
    maps = "https://www.google.com/maps/search/?api=1&query=" + addr_q
    # output=embed needs no API key, so there is no key to leak or expire
    embed = "https://maps.google.com/maps?q=" + addr_q + "&t=&z=15&ie=UTF8&iwloc=&output=embed"
    maps_href = html.escape(maps, quote=True)
    embed_src = html.escape(embed, quote=True)
    tel = re.sub(r"[^0-9]", "", store.get("phone", ""))

    # Photography. A store with no photos simply renders without them - we
    # never show one store's forecourt on another store's page.
    photos = store.get("photos", [])
    lead = lead_photo(store)
    if lead:
        lead_html = (
            f'<section class="shot shot-lead" aria-label="{BRAND} #{store["num"]} in {store["locality"]}">'
            f'<figure><img src="/assets/photos/{lead["f"]}.jpg" '
            f'srcset="/assets/photos/{lead["f"]}-800.jpg 800w, /assets/photos/{lead["f"]}.jpg 1400w" '
            f'sizes="100vw" width="1400" height="787" '
            f'alt="{html.escape(lead["alt"], quote=True)}" '
            f'fetchpriority="high" decoding="async">'
            f'<figcaption><b>{BRAND} #{store["num"]} &middot; {store["locality"]}</b>'
            f'<span>{store["street"]}</span></figcaption></figure></section>')
    else:
        lead_html = ""

    rest = [p for p in photos if p is not lead]
    if rest:
        items = "".join(
            f'<li><img src="/assets/photos/{p["f"]}-800.jpg" '
            f'srcset="/assets/photos/{p["f"]}-800.jpg 800w, /assets/photos/{p["f"]}.jpg 1400w" '
            f'sizes="(max-width:700px) 100vw, 33vw" width="800" height="450" '
            f'alt="{html.escape(p["alt"], quote=True)}" loading="lazy" decoding="async"></li>'
            for p in rest)
        gallery_html = (
            '<section class="sec" style="padding-top:0"><div class="wrap">'
            '<h2 class="display" style="font-size:var(--step-2);margin-bottom:1rem">'
            'Inside and out</h2>'
            f'<ul class="gallery">{items}</ul></div></section>')
    else:
        gallery_html = ""

    tenants = store.get("tenants", [])
    if tenants:
        size = f' Inside the {store["size"]} store:' if store.get("size") else ""
        rows = "".join(
            f'<div class="tenant"><h3>{t["name"]}</h3><p>{t["note"]}</p></div>' for t in tenants)
        tenants_html = (
            '<h2 class="display" style="font-size:var(--step-2);margin:2.2rem 0 .6rem">'
            "What&rsquo;s inside</h2>"
            f'<p style="color:var(--muted);margin:0 0 1rem;max-width:58ch">'
            f'More than a forecourt.{size}</p>'
            f'<div class="tenants">{rows}</div>')
    else:
        tenants_html = ""

    # Links to the live Google reviews, so there is no star count here to go stale.
    # Leave a review is a direct write-review URL, and only when we have the place id.
    review_bits = []
    if store.get("reviews") and store.get("mapsPlaceId"):
        review_bits.append(
            '<a href="https://search.google.com/local/reviews?placeid=' + html.escape(store["mapsPlaceId"], quote=True)
            + '" target="_blank" rel="noopener">Read our Google reviews</a>')
    if store.get("mapsPlaceId"):
        review_bits.append(
            '<a href="https://search.google.com/local/writereview?placeid=' + html.escape(store["mapsPlaceId"], quote=True)
            + '" target="_blank" rel="noopener">Leave a review</a>')
    reviews_html = ('<br><span class="review-links">' + "".join(review_bits) + "</span>") if review_bits else ""

    # Phone-only shortcuts. Call is omitted when the store has no number on file.
    store_name = f"{BRAND} #{store['num']}"
    call_btn = (
        f'<a class="btn btn-ghost" href="tel:{tel}" aria-label="Call {store_name}">Call</a>'
        if store.get("phone") else "")
    sticky_html = (
        f'<nav class="store-actions" aria-label="Quick actions for {store_name}">'
        f'<a class="btn btn-primary" href="{maps_href}" target="_blank" rel="noopener" '
        f'aria-label="Directions to {store_name}">Directions</a>'
        f'{call_btn}</nav>')

    body = f'''{TOPBAR}

<main id="main" tabindex="-1"><section class="hero"><div class="wrap hero-in" style="padding-top:clamp(7rem,13vw,9rem)">
<p class="label">{BRAND} #{store['num']} &middot; {city}</p>
<h1 class="shout" style="font-size:var(--step-3)">{h1}</h1>
<p class="lede">{store['blurb']}</p>
<address style="font-style:normal;font-size:var(--step-1);font-weight:700;margin-bottom:1.4rem">
{store['street']}<br>{city} {store['postal']}
<br><span style="font-weight:400">{hours_text(store)}</span>
{f'<br><span style="font-weight:400">Breakfast {store.get("breakfastHours", data["breakfastHours"])}</span>' if store.get("breakfast") else ""}
{f'<br><span style="font-weight:400">Lunch {store["lunchHours"]}</span>' if store.get("lunchHours") else ""}
{f'<br><a href="tel:{tel}" style="font-weight:700">{store["phone"]}</a>' if store.get("phone") else ""}
{reviews_html}
</address>
<div class="cta-row">
<a class="btn btn-primary" href="{maps_href}" target="_blank" rel="noopener">Get directions</a>
<a class="btn btn-ghost" href="/#locations">All {BRAND} locations</a>
</div></div></section>

{layout.truck_strip(store)}

{lead_html}

<section class="sec" style="padding-bottom:0"><div class="wrap">
<h2 class="display" style="font-size:var(--step-2);margin-bottom:1rem">Find us</h2>
<div class="map-frame">
<iframe src="{embed_src}" title="Map showing {BRAND} #{store['num']} at {store['street']}, {city}"
 loading="lazy" referrerpolicy="no-referrer-when-downgrade"
 allowfullscreen></iframe>
</div>
<p style="margin-top:.9rem"><a class="btn btn-ghost" href="{maps_href}" target="_blank" rel="noopener">Open in Google Maps</a></p>
</div></section>

{gallery_html}

<section class="sec"><div class="wrap">
<h2 class="display" style="font-size:var(--step-2);margin-bottom:1rem">Fuel at this store</h2>
<ul class="chips">{fuels}</ul>
{tenants_html}
{f'<h2 class="display" style="font-size:var(--step-2);margin:2.2rem 0 1rem">For drivers</h2><ul class="chips">{amen}</ul>' if amen else ""}
<h2 class="display" style="font-size:var(--step-2);margin:2.2rem 0 1rem">At this store</h2>
<ul class="chips">{tags}</ul>
</div></section>

{faq_html}</main>

<div class="stripe" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>
<footer class="site-foot"><div class="wrap">
<p><a href="/">&larr; All {BRAND} locations</a></p>
<p>{BRAND} Investments LLC &middot; Texas &middot; <a href="mailto:Admin@bodegahtx.com">Admin@bodegahtx.com</a> &middot; <a href="/privacy/">Privacy</a> &middot; <a href="/accessibility/">Accessibility</a></p>
</div></footer>
{sticky_html}'''

    page_css = (layout.TRUCK_CSS +
                ".faq{margin:0;max-width:70ch}.faq dt{font-weight:700;margin-top:1.1rem}"
                ".faq dd{margin:.25rem 0 0;line-height:1.55}"
                ".review-links{display:inline-flex;flex-wrap:wrap;align-items:center;gap:.15rem 1rem;font-weight:400}"
                ".review-links a{font-weight:400}"
                # Sticky Call / Directions bar: phones only. Desktop keeps the in-page CTAs.
                ".store-actions{display:none}"
                # Deep Roast ring: the shared button ring is Fuel orange, which disappears on the orange Directions button.
                ".store-actions .btn:focus-visible{outline:3px solid var(--text);outline-offset:3px}"
                "@media (max-width:820px){"
                ".store-actions{display:flex;position:fixed;left:0;right:0;bottom:0;z-index:80;"
                "gap:.6rem;align-items:stretch;"
                "padding:.7rem clamp(1.1rem,4vw,2.5rem) calc(.7rem + env(safe-area-inset-bottom,0px));"
                "background:color-mix(in srgb,var(--bg) 94%,transparent);"
                "backdrop-filter:blur(10px);border-top:1px solid var(--rule);"
                "box-shadow:0 -8px 24px rgba(59,0,0,.08)}"
                ".store-actions .btn{flex:1;justify-content:center;min-height:48px;padding:.85rem .6rem}"
                # Room so the bar never covers the footer or the last lines of the page.
                "body:has(.store-actions){padding-bottom:calc(5.6rem + env(safe-area-inset-bottom,0px))}"
                "body:has(.store-actions) a:focus-visible,"
                "body:has(.store-actions) button:focus-visible,"
                "body:has(.store-actions) summary:focus-visible,"
                "body:has(.store-actions) iframe:focus-visible{"
                "scroll-margin-bottom:calc(6.2rem + env(safe-area-inset-bottom,0px))}"
                "}")
    return (head(title, desc, canonical, f"<style>{css}{page_css}</style>\n{schema}", lead)
            + body + "\n</body>\n</html>\n")


NE_KEY  = "ne90"             # fuelCatalog key for ethanol-free gas
NE_SLUG = "ethanol-free-gas"  # its landing page: /ethanol-free-gas/

def ne_stores(data):
    """Open stores that sell ethanol-free gas. The landing page lists exactly these."""
    return [s for s in data["openStores"] if NE_KEY in s.get("fuels", [])]

def ethanol_page(data, css):
    """Landing page for 'ethanol free gas near me' searches.

    Built from the store data, so adding ne90 to a store's fuels puts it on
    this page (and in its title) with no other edits."""
    g = data["fuelCatalog"][NE_KEY]
    octane = g["octane"]
    stores = ne_stores(data)
    towns = list(dict.fromkeys(f"{s['locality']}, {s['region']}" for s in stores))
    where = " &amp; ".join(towns)
    where_plain = clean(where)
    canonical = f"{ORIGIN}/{NE_SLUG}/"
    title = f"Ethanol-Free Gas in {where_plain} — Non-Ethanol {octane} | {BRAND}"
    first = stores[0]
    desc = (f"Ethanol-free (non-ethanol) {octane}-octane gas at {BRAND} #{first['num']}, "
            f"{first['street']}, {first['locality']}, {first['region']}"
            + (", open 24 hours" if first.get("open24") else "")
            + ". For boats, mowers, ATVs, generators and classic cars.")
    if len(stores) > 1:
        desc = (f"Ethanol-free (non-ethanol) {octane}-octane gas at {len(stores)} {BRAND} stores in "
                f"{where_plain}. For boats, mowers, ATVs, generators and classic cars.")

    def hours_line(s):
        return "Open 24 hours" if s.get("open24") else clean(hours_text(s).replace("<br>", "; "))

    cards = []
    for s in stores:
        city = f"{s['locality']}, {s['region']}"
        addr_q = re.sub(r"\s+", "+", f"{s['street']}, {city} {s['postal']}")
        maps = "https://www.google.com/maps/search/?api=1&query=" + addr_q
        tel = re.sub(r"[^0-9]", "", s.get("phone", ""))
        phone = f'<br><a href="tel:{tel}">{s["phone"]}</a>' if s.get("phone") else ""
        cards.append(
            f'<div class="tenant"><h3>{BRAND} #{s["num"]} &middot; {s["locality"]}</h3>'
            f'<p>{s["street"]}<br>{city} {s["postal"]}<br>{hours_line(s)}{phone}</p>'
            f'<p class="cta-row" style="margin-top:.8rem">'
            f'<a class="btn btn-primary" href="{maps}" target="_blank" rel="noopener">Get directions</a>'
            f'<a class="btn btn-ghost" href="/{s["slug"]}/">Store page</a></p></div>')

    # The store's own photo of the ethanol-free pump sign, if it has one.
    pump = next((p for s in stores for p in s.get("photos", []) if "ethanol" in p["alt"].lower()), None)
    photo_html = (
        f'<section class="shot shot-lead"><figure><img src="/assets/photos/{pump["f"]}.jpg" '
        f'srcset="/assets/photos/{pump["f"]}-800.jpg 800w, /assets/photos/{pump["f"]}.jpg 1400w" '
        f'sizes="100vw" width="1400" height="787" alt="{html.escape(pump["alt"], quote=True)}" decoding="async">'
        f'</figure></section>') if pump else ""

    uses = ["Boats &amp; personal watercraft", "Mowers, trimmers &amp; chainsaws", "ATVs &amp; dirt bikes",
            "Generators", "Classic &amp; collector cars", "Anything that sits for a season"]
    uses_html = "".join(f"<li>{u}</li>" for u in uses)

    others = [s for s in data["openStores"] if s not in stores]
    only = (f"Right now ethanol-free gas is sold at {BRAND} #"
            + ", #".join(s["num"] for s in stores)
            + (f" only. Our other stores ({', '.join('#' + s['num'] for s in others)}) sell regular "
               f"unleaded, which can contain up to 10% ethanol." if others else "."))
    faq = [
        (f"Where can I buy ethanol-free gas in {where_plain}?",
         " ".join(f"{BRAND} #{s['num']}, {s['street']}, {s['locality']}, {s['region']} {s['postal']} "
                  f"({hours_line(s).lower()})." for s in stores)),
        ("What octane is your ethanol-free gas?", f"{octane} octane, with no ethanol blended in."),
        ("Why use ethanol-free gas?",
         "Ethanol attracts water. In fuel that sits in a boat tank, a mower or a generator, that water can "
         "separate out and cause hard starts and gummed-up carburetors. Ethanol-free gas stores better, which is "
         "why boat and small-engine owners look for it."),
        ("Can I use it in my everyday car?",
         f"Yes. Any gasoline car that runs on regular can run on non-ethanol {octane}."),
        ("Do all Bodega stores sell it?", only),
    ]
    if all(s.get("open24") for s in stores):
        faq.insert(1, ("Is it open 24 hours?", "Yes, 24 hours a day, 7 days a week."))

    schema = ('<script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "WebPage", "@id": canonical, "url": canonical,
        "name": clean(title), "description": desc,
        "about": [{"@id": f"{ORIGIN}/{s['slug']}/#store"} for s in stores],
    }) + '</script><script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": clean(q),
                        "acceptedAnswer": {"@type": "Answer", "text": clean(a)}} for q, a in faq],
    }) + '</script>')
    faq_html = "".join(f"<dt>{q}</dt><dd>{a}</dd>" for q, a in faq)

    body = f'''{TOPBAR}

<main id="main" tabindex="-1"><section class="hero"><div class="wrap hero-in" style="padding-top:clamp(7rem,13vw,9rem)">
<p class="label">Non-ethanol {octane} &middot; {where}</p>
<h1 class="shout" style="font-size:var(--step-3)">Ethanol-free gas in {" &amp; ".join(dict.fromkeys(s["locality"] for s in stores))}</h1>
<p class="lede">Non-ethanol {octane} at the pump{", 24 hours a day," if all(s.get("open24") for s in stores) else ""} at {BRAND} #{", #".join(s["num"] for s in stores)}. It&rsquo;s the fill-up boaters, mower crews and classic-car owners plan their trip around.</p>
</div></section>

{photo_html}

<section class="sec"><div class="wrap">
<h2 class="display" style="font-size:var(--step-2);margin-bottom:1rem">Where to get it</h2>
<div class="tenants">{"".join(cards)}</div>

<h2 class="display" style="font-size:var(--step-2);margin:2.2rem 0 1rem">Made for</h2>
<ul class="chips">{uses_html}</ul>
</div></section>

<section class="sec" style="padding-top:0"><div class="wrap">
<h2 class="display" style="font-size:var(--step-2);margin-bottom:1rem">Ethanol-free questions</h2>
<dl class="faq">{faq_html}</dl></div></section></main>

<div class="stripe" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>
<footer class="site-foot"><div class="wrap">
<p><a href="/">&larr; All {BRAND} locations</a></p>
<p>{BRAND} Investments LLC &middot; Texas &middot; <a href="mailto:Admin@bodegahtx.com">Admin@bodegahtx.com</a> &middot; <a href="/privacy/">Privacy</a> &middot; <a href="/accessibility/">Accessibility</a></p>
</div></footer>'''
    page_css = (".faq{margin:0;max-width:70ch}.faq dt{font-weight:700;margin-top:1.1rem}"
                ".faq dd{margin:.25rem 0 0;line-height:1.55}")
    return (head(title, desc, canonical, f"<style>{css}{page_css}</style>\n{schema}", pump)
            + body + "\n</body>\n</html>\n")


def not_found_page(data, css):
    """dist/404.html. Cloudflare serves it, with a real 404 status, for any
    address that doesn't exist (not_found_handling in wrangler.jsonc)."""
    rows = "".join(
        f'<li><a href="/{s["slug"]}/"><strong>{BRAND} #{s["num"]} &middot; {s["locality"]}</strong>'
        f'<span>{s["street"]}</span></a></li>' for s in data["openStores"])
    body = f'''{TOPBAR}

<main id="main" tabindex="-1"><section class="hero"><div class="wrap hero-in lost" style="padding-top:8rem">
<img src="/assets/bo.png" alt="" width="757" height="900">
<div><h1 class="shout" style="font-size:var(--step-3)">Wrong exit</h1>
<p class="lede">That page isn&rsquo;t here. Pick a store below, or head back to the homepage.</p>
<div class="cta-row"><a class="btn btn-primary" href="/">Go to the homepage</a></div></div>
</div></section>
<section class="sec" style="padding-top:0"><div class="wrap">
<h2 class="display" style="font-size:var(--step-2);margin-bottom:1rem">Our stores</h2>
<ul class="lost-stores">{rows}</ul></div></section></main>

<div class="stripe" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>
<footer class="site-foot"><div class="wrap">
<p>{BRAND} Investments LLC &middot; Texas &middot; <a href="mailto:Admin@bodegahtx.com">Admin@bodegahtx.com</a> &middot; <a href="/privacy/">Privacy</a> &middot; <a href="/accessibility/">Accessibility</a></p>
</div></footer>'''
    page_css = (".lost{display:flex;align-items:center;gap:clamp(1.4rem,5vw,3.4rem)}"
                ".lost img{width:clamp(110px,24vw,230px);height:auto;flex:none}.lost .lede{margin-top:.8rem}"
                ".lost-stores{list-style:none;margin:0;padding:0;display:grid;gap:0 2rem;"
                "grid-template-columns:repeat(auto-fit,minmax(260px,1fr))}"
                ".lost-stores a{display:flex;flex-direction:column;justify-content:center;min-height:64px;"
                "border-top:1px solid var(--rule);text-decoration:none}"
                ".lost-stores a:hover strong{text-decoration:underline}.lost-stores span{color:var(--muted)}"
                "@media (max-width:520px){.lost{flex-direction:column;align-items:flex-start}}")
    page = head(f"Page not found | {BRAND}", "That page isn't here. Find a Bodega gas station in Texas.",
                ORIGIN + "/", f'<meta name="robots" content="noindex">\n<style>{css}{page_css}</style>')
    # An error page has no address of its own, so it must not claim the homepage's.
    page = re.sub(r'<link rel="canonical"[^>]*>\n|<meta property="og:url"[^>]*>\n', "", page)
    return page + body + "\n</body>\n</html>\n"


def llms_txt(data):
    """Plain-language summary at /llms.txt so AI assistants get the facts right.
    Built from the same store data as the pages, so it never drifts."""
    fc = data["fuelCatalog"]
    def line(s):
        name = f"{BRAND} #{s['num']}" + (f" ({s['fuelBrand']})" if s.get("fuelBrand") else "")
        bits = [s["street"] + ", " + s["locality"] + ", " + s["region"] + " " + s["postal"]]
        if s.get("phone"):
            bits.append(s["phone"])
        bits.append("open 24 hours" if s.get("open24") else clean(hours_text(s).replace("<br>", "; ")))
        d = s.get("driver")
        if d:
            bits.append(f'{d["parking"]} truck parking spaces ({d["parkingNote"]}), {d["dieselLanes"]} diesel lanes, '
                        f'{d["showers"]} showers, {d.get("def", "")}')
        fuels = [fc[k]["name"] + (" " + fc[k]["octane"] if fc[k]["octane"] != "—" else "")
                 for k in s.get("fuels", []) if k in fc]
        if fuels:
            bits.append("fuel: " + ", ".join(fuels))
        inside = [t["name"] for t in s.get("tenants", [])]
        if inside:
            bits.append("inside: " + ", ".join(inside))
        return f"- [{name}]({ORIGIN}/{s['slug']}/): " + "; ".join(clean(b) for b in bits)
    stores = data["openStores"]
    out = [f"# {BRAND}", "",
           f"> {BRAND} is a group of gas stations and truck stops in Texas. Each store is operated by its own "
           "separate company; this website is run by Bodega Investments LLC. "
           "Known for clean restrooms, made-to-order breakfast tacos (Tacos by Bo) and Bo's Coffee, "
           "with two 24-hour truck stops on US-59 in Livingston.", "",
           "## Stores"] + [line(s) for s in stores] + [
           "", "## Ethanol-free gas",
           f"- [Ethanol-free gas]({ORIGIN}/{NE_SLUG}/): non-ethanol {fc[NE_KEY]['octane']} is sold only at "
           + ", ".join(f"{BRAND} #{s['num']} ({s['locality']})" for s in ne_stores(data)) + "."] + [
           "", "## Contact", "- Admin@bodegahtx.com", ""]
    return "\n".join(out)


PRIVACY_UPDATED = "December 12, 2026"

def privacy_page(css):
    """Plain-language privacy policy. Keep it true to what the site actually
    does: no forms, no cookies, no ad trackers. Cloudflare Web Analytics (cookieless)
    is switched on in the Cloudflare dashboard, not here. Update this before adding more."""
    title = f"Privacy Policy — {BRAND}"
    desc = "How bodegahtx.com handles your information: no accounts, no tracking cookies, no data sold."
    canonical = f"{ORIGIN}/privacy/"
    email = '<a href="mailto:Admin@bodegahtx.com">Admin@bodegahtx.com</a>'
    body = f'''{TOPBAR}

<main id="main" tabindex="-1"><section class="sec"><div class="wrap legal" style="max-width:72ch;padding-top:clamp(5rem,9vw,7rem)">
<p class="label">Last updated {PRIVACY_UPDATED}</p>
<h1 class="display" style="font-size:var(--step-3);margin:.4rem 0 1.2rem">Privacy Policy</h1>
<p class="lede">The short version: this website does not ask for your name, does not set tracking cookies,
and we do not sell anyone&rsquo;s information. Here are the details.</p>

<h2>Who we are</h2>
<p>This policy covers bodegahtx.com, run by {BRAND} Investments LLC. Each Bodega store in Texas is operated
by its own separate company. Questions go to {email}.</p>

<h2>What we collect on this website</h2>
<p>Nothing that identifies you directly. The site has no sign-up forms, no accounts and no checkout.
We do not use advertising trackers, and we do not set cookies.</p>
<p>We use Cloudflare Web Analytics to count visits and see how fast pages load. It does not use cookies or
track you across other websites.</p>
<p>Like every website, our hosting provider (Cloudflare) automatically records basic technical
information when a page loads: your IP address, browser type, the page requested and the time. This is
used to deliver the site, keep it secure and stop abuse. It is kept by Cloudflare under
<a href="https://www.cloudflare.com/privacypolicy/" target="_blank" rel="noopener">its own privacy policy</a>.</p>

<h2>Services that load on our pages</h2>
<p>To show fonts, maps and today&rsquo;s fuel prices, some pages load content from other companies. When
they do, your browser contacts those companies directly, and they can see your IP address and browser
details:</p>
<ul>
<li><strong>Google Fonts</strong> for the site&rsquo;s typefaces, and <strong>Google Maps</strong> on store pages
(<a href="https://policies.google.com/privacy" target="_blank" rel="noopener">Google privacy policy</a>).</li>
<li><strong>OpenStreetMap</strong> for the store map on the homepage
(<a href="https://osmfoundation.org/wiki/Privacy_Policy" target="_blank" rel="noopener">OSM privacy policy</a>),
with the map code served by <strong>unpkg</strong>.</li>
<li><strong>GitHub</strong>, which hosts the file our price board reads
(<a href="https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement" target="_blank" rel="noopener">GitHub privacy statement</a>).</li>
</ul>
<p>Links to Google Maps directions take you to Google&rsquo;s own site, where Google&rsquo;s policy applies.</p>

<h2>If you contact us</h2>
<p>If you email us, about a job or anything else, we use what you send only to reply and to handle your
request. We do not add you to a marketing list unless you ask us to, and we do not sell or rent your
information to anyone.</p>

<h2>In our stores</h2>
<p>This policy is about the website. Our stores use security cameras for safety, and card payments
at the pump and register are handled by our payment processors, not stored by this website.</p>

<h2>Children</h2>
<p>This site is not aimed at children under 13, and we do not knowingly collect information from them.</p>

<h2>Your choices</h2>
<p>You can ask us what information we hold about you from emails you have sent, and ask us to correct or
delete it, by writing to {email}. You can also block fonts and maps in your browser; the store addresses,
hours and phone numbers still work without them.</p>

<h2>Changes</h2>
<p>If we add anything that collects information, such as a text club, rewards or an application form, we
will update this page first and change the date at the top.</p>
</div></section></main>

<div class="stripe" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>
<footer class="site-foot"><div class="wrap">
<p><a href="/">&larr; All {BRAND} locations</a></p>
<p>{BRAND} Investments LLC &middot; Texas &middot; {email} &middot; <a href="/accessibility/">Accessibility</a></p>
</div></footer>'''
    return head(title, desc, canonical, f"<style>{css}{LEGAL_CSS}</style>") + body + "\n</body>\n</html>\n"


LEGAL_CSS = (".legal h2{font-size:var(--step-1);margin:2rem 0 .5rem}"
             ".legal p,.legal li{line-height:1.6}.legal ul{padding-left:1.2rem}"
             ".legal a{text-decoration:underline}")

def accessibility_page(css):
    """The accessibility statement; its wording is in layout.accessibility_main."""
    email = '<a href="mailto:Admin@bodegahtx.com">Admin@bodegahtx.com</a>'
    body = f'''{TOPBAR}

{layout.accessibility_main(email)}

<div class="stripe" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></div>
<footer class="site-foot"><div class="wrap">
<p><a href="/">&larr; All {BRAND} locations</a></p>
<p>{BRAND} Investments LLC &middot; Texas &middot; {email} &middot; <a href="/privacy/">Privacy</a></p>
</div></footer>'''
    return (head(f"Accessibility — {BRAND}", "How we keep bodegahtx.com usable for everyone, and how to tell us "
                 "if something on the site doesn't work for you.", f"{ORIGIN}/accessibility/",
                 f"<style>{css}{LEGAL_CSS}</style>") + body + "\n</body>\n</html>\n")


def build() -> Path:
    src, data = read_source()
    # The FIRST </style> closes the main stylesheet and ends the head region.
    # (rfind would catch the <noscript><style> inside the body and drag the
    #  whole page into <head>, which browsers silently paper over.)
    split = src.lower().find("</style>")
    if split == -1:
        raise SystemExit("build: no </style> found in index.html")
    split += len("</style>")
    frag_head, frag_body = src[:split], src[split:]
    css = re.search(r"<style>(.*?)</style>", frag_head, re.S).group(1)

    stores = data["openStores"]
    cities = sorted({s["locality"] for s in stores})
    home_title = f"{BRAND} — Gas Stations &amp; Truck Stops in Texas"
    # Google cuts descriptions off at about 155 characters.
    home_desc = (f"{len(stores)} Texas gas stations and truck stops in {', '.join(cities[:-1])} and {cities[-1]}: "
                 "ethanol-free gas, truck diesel and breakfast tacos.")

    graph = [{
        "@context": "https://schema.org", "@type": "Organization", "@id": ORIGIN + "/#org",
        "name": BRAND, "url": ORIGIN + "/", "logo": ORIGIN + "/assets/lockup.png",
        "email": "Admin@bodegahtx.com",
        "department": [{"@id": f"{ORIGIN}/{s['slug']}/#store"} for s in stores],
    }] + [store_schema(s, data["fuelCatalog"], data["breakfastHours"]) for s in stores]
    schema = "".join(f'<script type="application/ld+json">{json.dumps(n)}</script>' for n in graph)

    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()

    # A plain list of every location page, as a footer index.
    loc_links = "".join(
        f'<li><a href="/{st["slug"]}/">{BRAND} #{st["num"]} &mdash; '
        f'{st["locality"]}, {st["region"]}</a></li>' for st in stores)
    post_list = guides.load_posts(ROOT, include_drafts="--drafts" in sys.argv)
    if post_list:
        loc_links += f'<li><a href="/{guides.GUIDES}/">{BRAND} guides</a></li>'
    footer_nav = (
        '<nav class="foot-locs" aria-label="All locations"><h2>All locations</h2>'
        f'<ul>{loc_links}</ul></nav>')
    frag_body_out = layout.fill_home(frag_body.strip(), data).replace(
        '<div class="wrap foot-in">', footer_nav + '\n  <div class="wrap foot-in">', 1)

    # homepage: the fragment's own <title> is replaced by the targeted one
    fh = re.sub(r"<title>.*?</title>", "", frag_head, flags=re.S | re.I)
    home_photo = next((p for p in map(lead_photo, stores) if p), None)
    home = (head(clean(home_title), home_desc, ORIGIN + "/", fh.strip() + "\n" + schema, home_photo)
            + frag_body_out + "\n</body>\n</html>\n")
    (DIST / "index.html").write_text(home, encoding="utf-8")
    (DIST / "404.html").write_text(not_found_page(data, css), encoding="utf-8")

    for s_ in stores:
        d = DIST / s_["slug"]
        d.mkdir()
        (d / "index.html").write_text(location_page(s_, data, css), encoding="utf-8")

    (DIST / "privacy").mkdir()
    (DIST / "privacy" / "index.html").write_text(privacy_page(css), encoding="utf-8")
    (DIST / "accessibility").mkdir()
    (DIST / "accessibility" / "index.html").write_text(accessibility_page(css), encoding="utf-8")

    if ne_stores(data):
        (DIST / NE_SLUG).mkdir()
        (DIST / NE_SLUG / "index.html").write_text(ethanol_page(data, css), encoding="utf-8")

    urls = ([ORIGIN + "/"] + [f"{ORIGIN}/{s['slug']}/" for s in stores]
            + ([f"{ORIGIN}/{NE_SLUG}/"] if ne_stores(data) else []) + [ORIGIN + "/privacy/", ORIGIN + "/accessibility/"])
    urls += guides.write(DIST, post_list, data, css, head, ORIGIN, BRAND, "Admin@bodegahtx.com")
    (DIST / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    # Google Search Console second verification method. Google fetches this
    # exact filename and expects exactly this one line. Don't rename either.
    (DIST / "google5716dc86853a3145.html").write_text(
        "google-site-verification: google5716dc86853a3145.html\n", encoding="utf-8")
    (DIST / "llms.txt").write_text(llms_txt(data), encoding="utf-8")
    (DIST / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}/sitemap.xml\n", encoding="utf-8")

    shutil.copytree(ROOT / "assets", DIST / "assets")
    # Browsers and Google also request /favicon.ico at the root directly.
    shutil.copy(ROOT / "assets" / "favicon.ico", DIST / "favicon.ico")
    # Let other sites (e.g. Google Business Profile tools) read store photos.
    (DIST / "_headers").write_text(
        "/assets/photos/*\n  Access-Control-Allow-Origin: *\n", encoding="utf-8")
    print(f"built {DIST}/  -  homepage + {len(stores)} location pages, sitemap, robots")
    for s_ in stores:
        print(f"   /{s_['slug']}/  {BRAND} #{s_['num']} - {s_['locality']}, {s_['region']}")
    return DIST


def serve(directory: Path) -> None:
    import functools, http.server, socketserver
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    with socketserver.TCPServer(("", PORT), handler) as httpd:
        print(f"serving {directory} at http://localhost:{PORT}")
        httpd.serve_forever()


if __name__ == "__main__":
    out = build()
    if "--serve" in sys.argv:
        serve(out)
