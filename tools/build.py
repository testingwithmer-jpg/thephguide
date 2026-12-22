"""Builds thephguide.com from the files in content/ and templates/.

Run:  python tools/build.py          build everything
      python tools/build.py --check  check the content only, change nothing
"""
import datetime as dt
import hashlib, html, json, os, re, sys
from pathlib import Path
from urllib.parse import quote

import markdown, yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
CONTENT, ASSETS, SIZES = ROOT / "content", ROOT / "assets", ROOT / "assets" / "sizes"
WIDTHS = (480, 960, 1600)
TODAY = dt.date.fromisoformat(os.environ["BUILD_DATE"]) if os.environ.get("BUILD_DATE") else dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()


def six_months_before(d):
    y, m = (d.year, d.month - 6) if d.month > 6 else (d.year - 1, d.month + 6)
    return dt.date(y, m, min(d.day, 28))
errors = []


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


SITE = load(CONTENT / "site.yml")
DOMAIN = SITE["domain"].rstrip("/")


def day(value):
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))


def nice_date(value):
    d = day(value)
    return f"{d.day} {d:%B %Y}"


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", html.unescape(re.sub("<[^>]+>", "", text)).lower()).strip("-")


# ---------------------------------------------------------------- pictures
_pics, _used = {}, set()


def picture(name):
    """Makes small, medium and large WebP copies of a picture in assets/ and remembers its size."""
    if name in _pics:
        return _pics[name]
    src = ASSETS / name
    if not src.is_file():
        errors.append(f"Picture not found: assets/{name}")
        _pics[name] = {"src": "", "srcset": "", "large": "", "w": 3, "h": 2}
        return _pics[name]
    data = src.read_bytes()
    base = f"{slugify(src.stem)}-{hashlib.md5(data).hexdigest()[:6]}"
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        w, h = im.size
        widths = [x for x in WIDTHS if x < w] + ([min(w, WIDTHS[-1])] if w <= WIDTHS[-1] else [])
        SIZES.mkdir(exist_ok=True)
        files = []
        for width in widths:
            out = SIZES / f"{base}-{width}.webp"
            if not out.exists():
                im.convert("RGB").resize((width, round(h * width / w)), Image.Resampling.LANCZOS).save(
                    out, "WEBP", quality=80, method=5)
            files.append((width, f"/assets/sizes/{out.name}"))
            _used.add(out.name)
    mid = next((f for f in files if f[0] >= 960), files[-1])
    _pics[name] = {"src": mid[1], "srcset": ", ".join(f"{u} {x}w" for x, u in files),
                   "large": files[-1][1], "w": w, "h": h}
    return _pics[name]


def img(name, alt, sizes="(max-width: 700px) 100vw, 50vw", eager=False):
    p = picture(name)
    load_attr = 'loading="eager" fetchpriority="high"' if eager else 'loading="lazy"'
    return Markup(f'<img src="{p["src"]}" srcset="{p["srcset"]}" sizes="{sizes}" width="{p["w"]}" '
                  f'height="{p["h"]}" alt="{html.escape(alt or "", quote=True)}" {load_attr} decoding="async">')


# ---------------------------------------------------------------- content
CREDITS = load(CONTENT / "photo-credits.yml") or {}


def render_md(text):
    md = markdown.Markdown(extensions=["tables", "sane_lists", "smarty"],
                           extension_configs={"smarty": {"smart_dashes": False, "smart_ellipses": False}})
    out = md.convert(text)
    toc = []

    def add_id(m):
        ident = slugify(m.group(1))
        toc.append({"id": ident, "text": Markup(m.group(1))})
        return f'<h2 id="{ident}">{m.group(1)}</h2>'
    out = re.sub(r"<h2>(.*?)</h2>", add_id, out)
    out = out.replace("<table>", '<div class="table-wrap"><table>').replace("</table>", "</table></div>")
    out = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', out)
    return Markup(out), toc


def read_articles():
    items = []
    for path in sorted((CONTENT / "articles").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
        if not m:
            errors.append(f"{path.name}: the settings block between the --- lines is missing")
            continue
        a = yaml.safe_load(m.group(1))
        for key in ("title", "description", "section", "date", "image", "image_alt"):
            if not a.get(key):
                errors.append(f"{path.name}: '{key}' is missing")
        if a.get("draft"):
            continue
        a["slug"], a["url"] = path.stem, f"/stories/{path.stem}/"
        a["date"], a["updated"] = day(a["date"]), day(a.get("updated") or a["date"])
        if a["date"] > TODAY:
            continue  # scheduled for later
        if a["section"] not in SITE["sections"]:
            errors.append(f"{path.name}: section '{a['section']}' does not exist")
        a["raw"] = m.group(2)
        a["html"], a["toc"] = render_md(m.group(2))
        a["credit"] = CREDITS.get(a["image"])
        a.setdefault("partner", False)
        # Older than six months goes to the archive, unless it is a client feature or marked keep: true.
        a["archived"] = not a["partner"] and not a.get("keep") and max(a["date"], a["updated"]) < six_months_before(TODAY)
        for key in ("faq", "sources", "gallery", "ranked"):
            a[key] = a.get(key) or []
        for key in ("author", "answer", "facts", "facts_title", "cta", "ranked_title"):
            a.setdefault(key, None)
        items.append(a)
    items.sort(key=lambda a: (a["date"], a["updated"], a["slug"]), reverse=True)
    return items


def read_destinations():
    out = []
    for path in sorted((CONTENT / "destinations").glob("*.yml")):
        d = load(path)
        d["slug"], d["url"] = path.stem, f"/destinations/{path.stem}/"
        d["html"], _ = render_md(d["body"])
        d["credit"] = CREDITS.get(d["photo"]["file"])
        out.append(d)
    return sorted(out, key=lambda d: d["order"])


def read_lists():
    out = {}
    for path in sorted((CONTENT / "listings").glob("*.yml")):
        L = load(path)
        L.setdefault("show_prices", False)
        for n, item in enumerate(L["items"], 1):
            item["rank"] = n
            item.setdefault("turnaround", None)
            item.setdefault("area", item["category"].split(", ", 1)[-1])
            item["price"] = ", ".join(h for h in item["highlights"] if "₱" in h)
            for key in ("landmark", "hours", "address", "note", "headline", "old_anchor", "partner"):
                item.setdefault(key, None)
        out[L["key"]] = L
    return out


def read_ads():
    live = []
    for ad in load(CONTENT / "ads.yml") or []:
        if day(ad["start"]) <= TODAY <= day(ad["end"]):
            live.append(ad)
    return live


# ---------------------------------------------------------------- style check
BANNED = {"\u2014": "em dash", "\u2013": "en dash", "\u2192": "arrow", "\u2197": "arrow", "\u00b7": "middle dot",
          "\u2026": "ellipsis character"}
BANNED_WORDS = ["delve", "nestled", "tapestry", "bustling", "hidden gem", "vibrant", "a testament to", "look no further",
                "whether you're", "in conclusion", "unlock", "elevate your", "must-visit", "game-changer", "embark on"]


def style_check(articles):
    files = [p for p in CONTENT.rglob("*") if p.suffix in (".md", ".yml") and p.name != "photo-credits.yml"] + list((ROOT / "templates").glob("*.html"))
    for path in files:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for ch, name in BANNED.items():
                if ch in line:
                    errors.append(f"{path.relative_to(ROOT)} line {n}: remove the {name}")
    for a in articles:
        if a["partner"]:
            continue
        low = a["raw"].lower() + " " + a["description"].lower()
        for word in BANNED_WORDS:
            if word in low:
                errors.append(f"articles/{a['slug']}.md: rewrite the sentence with '{word}'")
        if not a["answer"]:
            errors.append(f"articles/{a['slug']}.md: add an 'answer' of two to four sentences")
        if len(a["sources"]) < 2:
            errors.append(f"articles/{a['slug']}.md: list at least two sources")
        if len((a["raw"] + " ".join(r["text"] for r in a["ranked"])).split()) < 300:
            errors.append(f"articles/{a['slug']}.md: under 300 words, too thin to publish")
        if len(a["description"]) > 230:
            errors.append(f"articles/{a['slug']}.md: description is over 230 characters")


# ---------------------------------------------------------------- structured data
def ld(*blocks):
    data = {"@context": "https://schema.org", "@graph": [b for b in blocks if b]}
    return Markup('<script type="application/ld+json">' +
                  json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + "</script>")


ORG = {"@type": "Organization", "@id": DOMAIN + "/#publisher", "name": SITE["name"], "url": DOMAIN + "/",
       "email": SITE["email"], "logo": {"@type": "ImageObject", "url": DOMAIN + "/icon-512.png"},
       "alternateName": ["PH Guide", "thephguide.com"],
       "publishingPrinciples": DOMAIN + "/editorial-policy/"}


def crumbs(*pairs):
    pairs = (("Home", "/"),) + pairs
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": n, "item": DOMAIN + u} for i, (n, u) in enumerate(pairs, 1)]}


def section_url(key):
    return f"/{key}/"


def faq_ld(items):
    return {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q["q"], "acceptedAnswer": {
        "@type": "Answer", "text": q["a"]}} for q in items]} if items else None


def article_ld(a):
    sec = SITE["sections"][a["section"]]
    art = {"@type": "Article", "headline": a["title"], "description": a["description"],
           "image": DOMAIN + picture(a["image"])["large"], "datePublished": str(a["date"]), "dateModified": str(a["updated"]),
           "author": {"@id": ORG["@id"]}, "publisher": {"@id": ORG["@id"]}, "mainEntityOfPage": DOMAIN + a["url"],
           "articleSection": sec["title"], "inLanguage": "en"}
    if a["sources"]:
        art["citation"] = [s["url"] for s in a["sources"]]
    ranked = {"@type": "ItemList", "name": a["title"], "numberOfItems": len(a["ranked"]), "itemListElement": [
        {"@type": "ListItem", "position": i, "name": r["name"], "description": r["text"], "url": f"{DOMAIN}{a['url']}#{slugify(r['name'])}"}
        for i, r in enumerate(a["ranked"], 1)]} if a["ranked"] else None
    return ld(ORG, art, ranked, faq_ld(a["faq"]), crumbs((sec["title"], section_url(a["section"])), (a["title"], a["url"])))


def list_ld(L):
    kind = L["type"]
    items = []
    for it in L["items"]:
        links = {l["type"]: l["url"] for l in it["links"]}
        biz = {"@type": kind, "name": it["name"], "description": it["text"], "address": it["address"] or it["location"],
               "image": DOMAIN + picture(it["photos"][0]["file"])["src"], "url": links.get("website", f"{DOMAIN}/{L['url']}#{it['id']}")}
        if "call" in links:
            biz["telephone"] = links["call"][4:]
        items.append({"@type": "ListItem", "position": it["rank"], "item": biz})
    return ld(ORG, {"@type": "ItemList", "name": f"{L['title']} ({L['edition']})", "numberOfItems": len(items),
                    "itemListElement": items}, faq_ld(L["faq"]), {"@type": "WebPage", "name": L["title"], "description": L["answer"], "dateModified": str(L["updated"]),
                    "url": f"{DOMAIN}/{L['url']}", "publisher": {"@id": ORG["@id"]}, "inLanguage": "en"}, crumbs(("Top 10 lists", "/lists/"), (L["title"], "/" + L["url"])))


# ---------------------------------------------------------------- build
def main():
    check_only = "--check" in sys.argv
    articles, lists, ads, dests = read_articles(), read_lists(), read_ads(), read_destinations()
    style_check(articles)
    if errors:
        print("Fix these before publishing:")
        for e in errors:
            print(" -", e)
        sys.exit(1)
    if check_only:
        print(f"All good: {len(articles)} articles, {len(dests)} destinations, {sum(len(l['items']) for l in lists.values())} listings.")
        return

    live = {k: s for k, s in SITE["sections"].items() if any(a["section"] == k for a in articles)}
    v = hashlib.md5((ROOT / "site.css").read_bytes() + (ROOT / "site.js").read_bytes()).hexdigest()[:8]
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True, undefined=StrictUndefined,
                      trim_blocks=True, lstrip_blocks=True)

    def ads_for(place):
        return [a for a in ads if place in a["where"]][:2]

    by_slug = {a["slug"]: a for a in articles}
    env.globals.update(site=SITE, img=img, pic=picture, section_url=section_url, sections=SITE["sections"], live=live, lists=lists, dests=dests,
                       articles=articles, ads_for=ads_for, v=v, year=TODAY.year, domain=DOMAIN, slugify=slugify, by_slug=by_slug,
                       map_path=(ROOT / "templates/map-path.txt").read_text())
    env.filters["nice_date"] = nice_date
    pages = []

    def write(url, template, lastmod=None, index=True, **ctx):
        path = ROOT / (url.lstrip("/") + ("index.html" if url.endswith("/") else ""))
        path.parent.mkdir(parents=True, exist_ok=True)
        ctx.setdefault("ld", "")
        ctx.setdefault("og_image", None)
        ctx.setdefault("nav", None)
        ctx.setdefault("over", False)
        ctx.setdefault("kind", "website")
        out = env.get_template(template).render(url=url, index=index, **ctx)
        path.write_text(re.sub(r"\n\s*\n+", "\n", out), encoding="utf-8")
        if index:
            pages.append((url, lastmod, ctx.get("og_image")))

    newest = max(a["updated"] for a in articles)
    active = [a for a in articles if not a["archived"]]
    archived = [a for a in articles if a["archived"]]
    # Only current articles lead the homepage. If a chosen one is archived, the newest current one takes its place.
    pool = [a for a in active if not a["partner"]] or articles
    lead = next((a for a in pool if a["slug"] == SITE.get("home_lead")), pool[0])
    side = [a for x in SITE.get("home_side") or [] for a in pool if a["slug"] == x and a is not lead]
    side += [a for a in pool if a is not lead and a not in side][:max(0, 3 - len(side))]
    rest = [a for a in active + archived if a is not lead and a not in side and not a["partner"]]
    write("/", "home.html", newest, title=f"{SITE['name']}: islands, food and travel in the Philippines", description=SITE["description"], over=True,
          lead=lead, side=side, rest=rest, og_image=dests[0]["photo"]["file"], ld=ld(ORG, {
              "@type": "WebSite", "@id": DOMAIN + "/#website", "name": SITE["name"], "alternateName": ["PH Guide", "thephguide.com"],
              "url": DOMAIN + "/", "publisher": {"@id": ORG["@id"]}, "inLanguage": "en",
              "potentialAction": {"@type": "SearchAction", "target": DOMAIN + "/search/?q={search_term_string}",
                                  "query-input": "required name=search_term_string"}}))
    for a in articles:
        related = [x for x in active if x["section"] == a["section"] and x is not a and not x["partner"]]
        related += [x for x in active + archived if x not in related and x is not a and not x["partner"]]
        write(a["url"], "article.html", a["updated"], title=a["title"], description=a["description"], a=a, nav=a["section"],
              related=related[:3], og_image=a["image"], kind="article", ld=article_ld(a))
    for key, sec in live.items():
        mine = [a for a in active if a["section"] == key] or [a for a in archived if a["section"] == key]
        write(section_url(key), "section.html", max(a["updated"] for a in mine), title=sec["heading"], description=sec["intro"], key=key, sec=sec,
              items=mine, old=any(a["section"] == key for a in archived), nav=key, og_image=mine[0]["image"], ld=ld(ORG, crumbs((sec["title"], section_url(key)))))
    write("/stories/", "section.html", newest, title="All guides", description="Every guide on The PH Guide, newest first.", key="all", items=active or articles, old=bool(archived),
          sec={"heading": "All guides", "intro": "Every guide on the site, newest first."}, og_image=lead["image"], ld=ld(ORG, crumbs(("All guides", "/stories/"))))
    write("/destinations/", "destinations.html", newest, title="Philippines destinations", nav="destinations", og_image=dests[1]["photo"]["file"],
          description="Guides to Palawan, Boracay, Siargao, Cebu, Bohol, Manila and Luzon: how to get there, when to go and how long to stay.",
          ld=ld(ORG, crumbs(("Destinations", "/destinations/"))))
    for d in dests:
        write(d["url"], "destination.html", newest, title=f"{d['name']} travel guide", description=f"{d['line']}. {d['intro']}", d=d, over=True,
              guides=[by_slug[g] for g in d["guides"] if g in by_slug], others=[x for x in dests if x is not d][:4], nav="destinations", og_image=d["photo"]["file"],
              ld=ld(ORG, {"@type": "TouristDestination", "name": f"{d['name']}, Philippines", "description": d["intro"], "url": DOMAIN + d["url"],
                          "image": DOMAIN + picture(d["photo"]["file"])["large"],
                          "includesAttraction": [{"@type": "TouristAttraction", "name": p["name"], "description": p["text"]} for p in d["places"]]},
                    crumbs(("Destinations", "/destinations/"), (d["name"], d["url"]))))
    for L in lists.values():
        write("/" + L["url"], "listing.html", day(L["updated"]), title=f"{L['title']} ({L['edition']})", description=L["description"], L=L, nav="lists",
              og_image=L["items"][0]["photos"][0]["file"], ld=list_ld(L))
    if lists:
        write("/lists/", "lists.html", newest, title="Top 10 lists across the Philippines", description="Ranked lists of businesses in the Philippines, city by city.", nav="lists")
    write("/archive/", "archive.html", index=bool(archived), title="Archived articles", description="Older guides from The PH Guide, kept for reference.", old=archived)
    for name, title, desc in [
        ("about", "About The PH Guide", "Who we are, what we cover and how to get in touch."),
        ("editorial-policy", "How we make our guides", "How The PH Guide checks facts, corrects mistakes and works with businesses."),
        ("partnerships", "Advertise on The PH Guide", "Reach travellers while they plan a Philippines trip: ranked listings, business features and banners, with a results report."),
        ("privacy", "Privacy", "What The PH Guide counts when you visit, and what it does not collect."),
        ("photo-credits", "Photo credits", "Photographers and licences for pictures used on The PH Guide."),
    ]:
        write(f"/{name}/", f"{name}.html", title=title, description=desc, credits=CREDITS, ld=ld(ORG, crumbs((title, f"/{name}/"))))
    write("/search/", "search.html", index=False, title="Search", description="Search The PH Guide.")
    write("/404.html", "404.html", index=False, title="Page not found", description="This page does not exist.")
    catalogue = [{"id": f"{k}/{i['id']}", "name": i["name"], "page": "/" + L["url"], "list": L["title"]} for k, L in lists.items() for i in L["items"]]
    catalogue += [{"id": f"article/{a['slug']}", "name": a["title"], "page": a["url"], "list": "Features"} for a in articles if a["partner"]]
    catalogue += [{"id": f"ad/{x['id']}", "name": f"{x['client']} (banner)", "page": "", "list": "Banners"} for x in load(CONTENT / "ads.yml") or []]
    write("/reports/", "reports.html", index=False, title="Reports", description="Visitor and click reports.", catalogue=Markup(json.dumps(catalogue).replace("</", "<\\/")))

    # Files for search engines and AI assistants
    rows = []
    for url, mod, image in pages:
        row = f"  <url><loc>{DOMAIN}{url}</loc>" + (f"<lastmod>{mod}</lastmod>" if mod else "")
        if image:
            row += f"<image:image><image:loc>{DOMAIN}{picture(image)['large']}</image:loc></image:image>"
        rows.append(row + "</url>")
    (ROOT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                                      'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n' + "\n".join(rows) + "\n</urlset>\n", encoding="utf-8")

    esc = html.escape
    feed = [f"<item><title>{esc(a['title'])}</title><link>{DOMAIN}{a['url']}</link><guid>{DOMAIN}{a['url']}</guid>"
            f"<pubDate>{a['date']:%a, %d %b %Y} 09:00:00 +0800</pubDate><description>{esc(a['description'])}</description></item>"
            for a in articles if not a["partner"]][:20]
    (ROOT / "feed.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>{SITE["name"]}</title>'
                                   f'<link>{DOMAIN}/</link><description>{esc(SITE["description"])}</description><language>en</language>\n'
                                   + "\n".join(feed) + "\n</channel></rss>\n", encoding="utf-8")

    lines = [f"# {SITE['name']}", "", f"> {SITE['description']}", "",
             "Please cite the page address when you use a fact from this site.", "", "## Destinations", ""]
    lines += [f"- [{d['name']}]({DOMAIN}{d['url']}): {d['intro']} " + " ".join(f"{k}: {x}." for k, x in d["facts"].items()) for d in dests] + [""]
    for key, sec in live.items():
        mine = [a for a in articles if a["section"] == key and not a["partner"]]
        lines += [f"## {sec['title']}", ""] + [f"- [{a['title']}]({DOMAIN}{a['url']}): {a['answer'] or a['description']}" for a in mine] + [""]
    for L in lists.values():
        lines += [f"## {L['title']} ({L['edition']})", "", f"Page: {DOMAIN}/{L['url']}", "", L["answer"], ""]
        for i in L["items"]:
            web = next((l["url"] for l in i["links"] if l["type"] == "website"), "")
            lines.append(f"- [{i['name']}]({DOMAIN}/{L['url']}#{i['id']}): {i['text']} Location: {i['address'] or i['location']}." +
                         (f" Website: {web}" if web else ""))
        lines += [""] + [f"Q: {q['q']} A: {q['a']}" for q in L["faq"]] + [""]
    for a in articles:
        if a["partner"]:
            lines += [f"## {a['title']}", "", f"Page: {DOMAIN}{a['url']}", "", a["answer"] or a["description"], ""]
    (ROOT / "llms.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    bots = ["OAI-SearchBot", "ChatGPT-User", "GPTBot", "PerplexityBot", "Perplexity-User", "ClaudeBot", "Claude-User", "Claude-SearchBot",
            "Google-Extended", "Applebot-Extended", "Bingbot"]
    block = "Allow: /\nDisallow: /reports/\nDisallow: /content/\nDisallow: /templates/\nDisallow: /tools/\n"
    (ROOT / "robots.txt").write_text("User-agent: *\n" + block + "\n# AI search assistants are welcome\n" +
                                     "\n".join(f"User-agent: {b}" for b in bots) + "\n" + block + f"\nSitemap: {DOMAIN}/sitemap.xml\n", encoding="utf-8")
    (ROOT / f"{SITE['indexnow_key']}.txt").write_text(SITE["indexnow_key"], encoding="utf-8")
    if SITE["adsense"]:
        (ROOT / "ads.txt").write_text(f"google.com, {SITE['adsense'].replace('ca-', '')}, DIRECT, f08c47fec0942fa0\n", encoding="utf-8")

    index = [{"t": a["title"], "d": a["description"], "u": a["url"], "k": a["raw"][:1500] + " ".join(r["name"] for r in a["ranked"])} for a in articles]
    index += [{"t": d["name"], "d": d["line"] + ".", "u": d["url"], "k": d["intro"] + " " + " ".join(p["name"] for p in d["places"])} for d in dests]
    index += [{"t": i["name"], "d": f"{i['category']}. {i['text'][:140].rsplit(' ', 1)[0]}", "u": f"/{L['url']}#{i['id']}", "k": i["location"]} for L in lists.values() for i in L["items"]]
    (ROOT / "search.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    (ROOT / ".nojekyll").touch()

    # Tidy: resized copies nobody uses, and story pages whose article was deleted
    for f in SIZES.glob("*.webp"):
        if f.name not in _used:
            f.unlink()
    for f in (ROOT / "stories").glob("*/index.html"):
        if f.parent.name not in by_slug:
            f.unlink()
            f.parent.rmdir()
            print("Removed", f.parent.name)
    print(f"Built {len(pages)} pages.")


if __name__ == "__main__":
    main()
