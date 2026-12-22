"""Find openly licensed photos on Wikimedia Commons.

Reads image-request.json: [{"id": "wat-arun", "query": "Wat Arun river", "n": 6}]
Writes candidates/<id>/<number>.jpg, candidates/<id>/sheet.jpg and candidates/<id>/meta.json.
Runs in GitHub Actions on branches named image-request/<anything>.
"""
import html, io, json, re, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps

UA = {"User-Agent": "ThePHGuide/1.0 (https://www.thephguide.com; admin@thephguide.com)"}
API = "https://commons.wikimedia.org/w/api.php?"
OK = re.compile(r"^(cc0|cc by(-sa)? \d|public domain|pd)", re.I)


def get(url):
    """Wikimedia asks clients to slow down with a Retry-After header. Respect it."""
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            wait = int(exc.headers.get("Retry-After") or 0) or 10 * (attempt + 1)
            print("HTTP", exc.code, "waiting", wait)
            time.sleep(min(wait, 90))
        except Exception as exc:
            print("retry", attempt, exc)
            time.sleep(5)
    return None


def clean(value):
    text = html.unescape(re.sub(r"<[^>]+>", "", value or ""))
    return re.sub(r"\s+", " ", text).strip()


def search(query):
    params = dict(action="query", format="json", generator="search", gsrnamespace=6, gsrlimit=40,
                  gsrsearch=f"filetype:bitmap {query}", prop="imageinfo",
                  iiprop="url|size|extmetadata|mime", iiurlwidth=1920)
    pages = []
    for attempt in range(4):
        reply = json.loads(get(API + urllib.parse.urlencode(params)) or b"{}")
        pages = reply.get("query", {}).get("pages", {}).values()
        if pages:
            break
        print("no results for", query, json.dumps(reply)[:200])
        if "error" not in reply:
            break
        time.sleep(20 * (attempt + 1))
    for page in sorted(pages, key=lambda p: p.get("index", 0)):
        info = page["imageinfo"][0]
        meta = info.get("extmetadata", {})
        licence = clean(meta.get("LicenseShortName", {}).get("value"))
        if info["width"] < 1400 or info["width"] < info["height"] * 1.15 or not OK.match(licence):
            continue
        if info.get("mime") != "image/jpeg":
            continue
        yield {"title": page["title"], "page": info["descriptionurl"],
               "author": clean(meta.get("Artist", {}).get("value"))[:90] or "Unknown",
               "licence": licence, "licence_url": meta.get("LicenseUrl", {}).get("value", ""),
               "description": clean(meta.get("ImageDescription", {}).get("value"))[:300],
               "taken": clean(meta.get("DateTimeOriginal", {}).get("value"))[:30],
               "src": info.get("thumburl") or info["url"]}


for req in json.loads(Path("image-request.json").read_text()):
    out = Path("candidates") / req["id"]
    if (out / "meta.json").exists():
        continue
    out.mkdir(parents=True, exist_ok=True)
    kept = []
    for cand in search(req["query"]):
        data = get(cand["src"])
        time.sleep(1.5)
        if not data:
            continue
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        im.thumbnail((1600, 1600))
        cand["n"] = len(kept) + 1
        im.save(out / f"{cand['n']}.jpg", quality=86)
        kept.append(cand)
        if len(kept) >= req.get("n", 6):
            break
    time.sleep(3)
    if not kept:
        print(req["id"], "nothing found, try a different query")
        continue
    (out / "meta.json").write_text(json.dumps(kept, indent=1, ensure_ascii=False))
    sheet = Image.new("RGB", (1260, 300 * ((len(kept) + 2) // 3) or 60), "white")
    draw = ImageDraw.Draw(sheet)
    for i, cand in enumerate(kept):
        im = Image.open(out / f"{cand['n']}.jpg")
        im.thumbnail((410, 270))
        x, y = (i % 3) * 420, (i // 3) * 300
        sheet.paste(im, (x, y))
        draw.text((x + 4, y + 276), f"{cand['n']}  {cand['title'][5:60]}".encode("ascii", "replace").decode(), fill="black")
    sheet.save(out / "sheet.jpg", quality=80)
    print(req["id"], len(kept))
