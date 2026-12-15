"""Fetch AI news from RSS feeds and rebuild the Morning / Evening page.

Runs from GitHub Actions at 11:00 IST (Morning) and 20:00 IST (Evening).
Each run refreshes only its own edition and keeps the other one.
"""
import datetime
import html
import json
import os
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
DATA_FILE = DOCS / "data.json"
PAGE_FILE = DOCS / "index.html"

# Check these feed URLs once; sites occasionally change them.
FEEDS = [
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("MIT Technology Review", "https://www.technologyreview.com/topic/artificial-intelligence/feed"),
    ("Google AI Blog", "https://blog.google/technology/ai/rss/"),
]
PER_FEED = 4
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
ATOM = "{http://www.w3.org/2005/Atom}"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "ai-news-bot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def parse_items(xml_bytes, limit):
    root = ET.fromstring(xml_bytes)
    found = []
    # RSS uses <item>, Atom uses <entry>
    for node in list(root.iter("item")) + list(root.iter(ATOM + "entry")):
        title = (node.findtext("title") or node.findtext(ATOM + "title") or "").strip()
        link = (node.findtext("link") or "").strip()
        if not link:
            link_el = node.find(ATOM + "link")
            if link_el is not None:
                link = (link_el.get("href") or "").strip()
        if title and link:
            found.append({"title": title, "link": link})
        if len(found) >= limit:
            break
    return found


def collect_stories():
    stories = []
    for name, url in FEEDS:
        try:
            for item in parse_items(fetch(url), PER_FEED):
                stories.append({"source": name, **item})
        except Exception as exc:  # keep going if one feed fails
            print(f"Skipping {name}: {exc}", file=sys.stderr)
    return stories


def current_edition(now_ist):
    override = os.environ.get("EDITION", "").strip().title()
    if override in ("Morning", "Evening"):
        return override
    return "Morning" if now_ist.hour < 16 else "Evening"


def load_data():
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return {"morning": None, "evening": None}


def render(data, latest):
    def section(key, label):
        block = data.get(key)
        head = f"<h2>{label} edition</h2>"
        if not block:
            return head + "<p class='muted'>Not published yet.</p>"
        cards = []
        for s in block["stories"]:
            cards.append(
                f'<a class="card" href="{html.escape(s["link"])}" target="_blank" rel="noopener">'
                f'<div class="title">{html.escape(s["title"])}</div>'
                f'<div class="meta">{html.escape(s["source"])} &rarr;</div></a>'
            )
        stamp = html.escape(block["updated"])
        return head + f"<p class='muted'>Updated {stamp}</p>" + "".join(cards)

    social = (
        "<h2>Social</h2>"
        '<a class="card" href="https://x.com/search?q=AI%20news&amp;f=live" target="_blank" rel="noopener">'
        '<div class="title">AI news on X</div><div class="meta">Live search &rarr;</div></a>'
        '<a class="card" href="https://www.linkedin.com/search/results/content/?keywords=AI%20news&amp;sortBy=%22date_posted%22" target="_blank" rel="noopener">'
        '<div class="title">AI news on LinkedIn</div><div class="meta">Newest first &rarr;</div></a>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Daily AI News</title>
<style>
  :root {{ --bg:#f5f6f8; --surface:#fff; --text:#14171f; --muted:#5b6372; --accent:#2b59c3; --border:#e2e5eb; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg:#0f1116; --surface:#181b23; --text:#eef0f4; --muted:#9aa3b2; --accent:#7aa2ff; --border:#262b36; }}
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--text);
    font-family: system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; line-height:1.45; }}
  main {{ max-width:640px; margin:0 auto; padding:16px; }}
  h1 {{ font-size:1.5rem; margin:0 0 4px; }}
  h2 {{ font-size:.8rem; text-transform:uppercase; letter-spacing:.06em; color:var(--muted); margin:24px 0 8px; }}
  .muted {{ color:var(--muted); font-size:.85rem; margin:0 0 8px; }}
  .card {{ display:block; text-decoration:none; color:inherit; background:var(--surface);
    border:1px solid var(--border); border-radius:14px; padding:14px 16px; margin-bottom:10px; }}
  .card:active {{ transform:scale(.98); }}
  .card .title {{ font-weight:600; margin-bottom:4px; }}
  .card .meta {{ font-size:.8rem; color:var(--accent); }}
</style>
</head>
<body>
<main>
  <h1>Daily AI News</h1>
  <p class="muted">Morning 11:00 IST &middot; Evening 20:00 IST &middot; Latest: {latest}</p>
  {section("morning", "Morning")}
  {section("evening", "Evening")}
  {social}
</main>
</body>
</html>
"""


def main():
    now_ist = datetime.datetime.now(IST)
    edition = current_edition(now_ist)
    key = edition.lower()

    stories = collect_stories()
    data = load_data()

    if not stories:
        print("No stories fetched; keeping the previous edition.", file=sys.stderr)
        return

    data[key] = {
        "updated": now_ist.strftime("%d %b %Y, %H:%M IST"),
        "stories": stories,
    }

    DOCS.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    PAGE_FILE.write_text(render(data, edition), encoding="utf-8")
    print(f"Updated {edition} edition with {len(stories)} stories.")


if __name__ == "__main__":
    main()
