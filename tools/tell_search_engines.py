"""Sends pages updated in the last three days to IndexNow (Bing, which also feeds Copilot and ChatGPT search)."""
import datetime as dt, json, re, urllib.request
from pathlib import Path
import yaml

root = Path(__file__).resolve().parent.parent
site = yaml.safe_load((root / "content/site.yml").read_text(encoding="utf-8"))
since = str(dt.date.today() - dt.timedelta(days=3))
urls = [u for u, d in re.findall(r"<loc>(.*?)</loc><lastmod>(.*?)</lastmod>", (root / "sitemap.xml").read_text(encoding="utf-8")) if d >= since]
if urls:
    body = json.dumps({"host": site["domain"].split("//")[1], "key": site["indexnow_key"],
                       "keyLocation": f"{site['domain']}/{site['indexnow_key']}.txt", "urlList": urls}).encode()
    req = urllib.request.Request("https://api.indexnow.org/indexnow", body, {"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print(len(urls), "pages sent,", r.status)
else:
    print("No recent changes.")
