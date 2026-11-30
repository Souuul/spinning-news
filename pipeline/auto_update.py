#!/usr/bin/env python3
"""
SPINNING NEWS - automatic news update (rules + AI: a local model or an LLM API)

Two sources, two destinations:

  python pipeline/auto_update.py                 Wikipedia "Portal:Current events" -> data/live-news.js
  python pipeline/auto_update.py --push          ... and commit + push that file (GitHub Pages redeploys)
  python pipeline/auto_update.py --source rss --feed URL [--post http://localhost:8080]
                                                 a news RSS feed -> your own server's POST /api/events
  python pipeline/auto_update.py --reviewed-only  Wikipedia, publishing only stories whose Korean text
                                                 is in pipeline/editorial.json (written or checked by an editor)

How a story is made:
- Where it happens and its category come from rules: the Wikipedia links of each item (country
  articles, and the coordinates of linked places checked against the country map), or the
  country words of a Korean headline.
- A language model writes the Korean headline, map label, summary and the relation between two
  countries: a local model through Ollama (default qwen3:8b) or an LLM API (--llm openai|anthropic,
  see pipeline/llm.py). Answers that aren't usable Korean are dropped.
- Reviewed text: pipeline/editorial.json ({"editor": name, "stories": {story id: {title, brief,
  summary, detail, place, relation[, country]}}}) replaces the model's text for those stories. Every
  Wikipedia run lists the stories that have none in pipeline/logs/pending.json, for the editor.
  With --reviewed-only no model is called and only reviewed stories are published.
- Nothing is published when a run looks wrong (no source, too few stories, too many dropped):
  the previous data file stays and the run ends with an error code, logged for monitoring.

Licences: Wikipedia text is CC BY-SA 4.0, so data/live-news.js (machine-translated summaries of it)
is CC BY-SA 4.0 as well, with attribution in the file and in the app. News feeds belong to their
publishers: the RSS mode is meant for your own server, not for republishing.

Environment: SPINNING_NEWS_LLM (ollama | openai | anthropic), SPINNING_NEWS_MODEL, SPINNING_NEWS_OLLAMA,
SPINNING_NEWS_API_BASE, SPINNING_NEWS_API_KEY (see pipeline/llm.py), SPINNING_NEWS_TOKEN (sent to your
server in RSS mode), SPINNING_NEWS_CONTACT (added to the User-Agent sent to Wikipedia, e.g. a URL or e-mail).
"""

import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import llm  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA_FILE = os.path.join(ROOT, "data", "live-news.js")
CACHE_DIR = os.path.join(HERE, ".cache")
LOG_DIR = os.path.join(HERE, "logs")
STATUS_FILE = os.path.join(LOG_DIR, "last-run.json")

# Wikimedia asks automated clients to say who they are: the project page, or your own contact (SPINNING_NEWS_CONTACT)
UA = f"SpinningNews/1.0 ({os.environ.get('SPINNING_NEWS_CONTACT') or 'https://github.com/Souuul/spinning-news'}) python-urllib"
WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_RAW = "https://en.wikipedia.org/w/index.php?title={}&action=raw"
WIKI_PAGE = "https://en.wikipedia.org/wiki/{}"

# story ids (one per line, "#" comments) that must not be published, e.g. ones a reviewer found wrong
BLOCKLIST_FILE = os.path.join(HERE, "blocklist.txt")
# Korean text written or checked by an editor, per story id; it wins over the model's text
EDITORIAL_FILE = os.path.join(HERE, "editorial.json")
PENDING_FILE = os.path.join(LOG_DIR, "pending.json")
EDITORIAL_KEYS = ("title", "brief", "summary", "detail", "place", "relation", "country")
MAX_EVENTS = 250
MIN_EVENTS = 5
MAX_DROP_RATIO = 0.5

CATEGORY_OF_HEADING = {
    "armed conflicts and attacks": "conflict",
    "disasters and accidents": "crisis",
    "health and environment": "crisis",
    "health": "crisis",
    "environment": "crisis",
    "international relations": "treaty",
    "politics and elections": "treaty",
    "business and economy": "trade",
    "economy": "trade",
    "science and technology": "tech",
    "law and crime": "other",
    "arts and culture": "other",
    "sports": "other",
    "religion": "other",
}
SPACE_WORDS = re.compile(r"\b(spacecraft|space station|satellite|rocket|launch(?:es|ed)? into|orbit|lunar|moon|mars|nasa|esa|spacex|astronaut)\b", re.I)
BASE_IMPACT = {"conflict": 72, "crisis": 68, "treaty": 62, "trade": 58, "tech": 55, "space": 55, "other": 45}
DEATHS = re.compile(r"(?:at least |more than |over )?(\d[\d,]*)\s+(?:people\s+)?(?:are |were |have been )?(?:killed|dead|die|died)", re.I)


# --------------------------------------------------------------------------- utilities
def log(msg):
    os.makedirs(LOG_DIR, exist_ok=True)
    line = f"{dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    if sys.stdout is not None:  # pythonw (the scheduled task) has no console
        print(line, flush=True)
    with open(os.path.join(LOG_DIR, "auto_update.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def fetch(url, timeout=30, tries=3):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read(4_000_001)
        except urllib.error.HTTPError as exc:
            # Wikipedia answers 429 (or 503) when asked too fast: wait as told, then try again
            if exc.code not in (429, 503) or attempt == tries - 1:
                raise
            wait = exc.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 60) if wait.isdigit() else 5 * (attempt + 1))


def load_json(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def flag(code):
    return "".join(chr(0x1F1E6 + ord(c) - 65) for c in code) if re.fullmatch(r"[A-Z]{2}", code or "") else "🌐"


class Cache:
    """Model answers keyed by input text, so an hourly run only asks about new stories."""

    def __init__(self, name):
        self.path = os.path.join(CACHE_DIR, name)
        self.data = load_json(self.path, {})
        self.used = set()

    def key(self, *parts):
        return hashlib.sha1("\x1f".join([llm.cache_id(), llm.PROMPT_VERSION, *parts]).encode("utf-8")).hexdigest()

    def get(self, k):
        if k in self.data:
            self.used.add(k)
            return self.data[k]
        return None

    def put(self, k, v):
        self.data[k] = v
        self.used.add(k)

    def save(self):
        # keep what this run used plus the most recent others, so the file doesn't grow forever
        keep = {k: v for k, v in self.data.items() if k in self.used}
        for k in list(self.data)[-400:]:
            keep.setdefault(k, self.data[k])
        save_json(self.path, keep)


# --------------------------------------------------------------------------- Wikipedia
LINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
EXTREF = re.compile(r"\[(https?://[^\s\]]+)\s+\(([^)\]]*)\)\]")
TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")


def plain(wikitext):
    t = EXTREF.sub("", wikitext)
    t = TEMPLATE.sub("", t)
    t = LINK.sub(lambda m: m.group(2) if m.group(2) is not None else m.group(1), t)
    t = re.sub(r"\[https?://\S+\s+([^\]]*)\]", r"\1", t)
    t = re.sub(r"'{2,}", "", t)
    t = re.sub(r"<ref[^>]*>.*?</ref>|<[^>]+>", "", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def links(wikitext):
    return [m.group(1).strip().replace("_", " ") for m in LINK.finditer(wikitext)]


def ext_sources(wikitext):
    out = []
    for url, name in EXTREF.findall(wikitext):
        name = re.sub(r"'{2,}", "", name).strip()
        if name and len(out) < 6:
            out.append({"name": name[:80], "type": "Press", "url": url[:500]})
    return out


def parse_day(day, raw):
    """Leaf items of one Current-events day page, each with its heading and parent topics."""
    text = raw.split("<!-- All news items below this line -->")[-1].split("<!-- All news items above this line -->")[0]
    rows, heading = [], ""
    for line in text.splitlines():
        line = line.rstrip()
        m = re.fullmatch(r"\s*'''(.+?)'''\s*", line) or re.fullmatch(r";\s*(.+)", line)
        if m:
            heading = plain(m.group(1)).lower()
            rows.append(("H", 0, heading))
            continue
        m = re.match(r"(\*+)\s*(.*)", line)
        if m and m.group(2):
            rows.append(("B", len(m.group(1)), m.group(2)))
    items, stack = [], []
    for i, (kind, level, content) in enumerate(rows):
        if kind == "H":
            heading, stack = content, []
            continue
        stack = [s for s in stack if s[0] < level]
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        is_leaf = not (nxt and nxt[0] == "B" and nxt[1] > level)
        if is_leaf:
            items.append({"date": day, "heading": heading, "wiki": content, "parents": [s[1] for s in stack]})
        stack.append((level, content))
    return items


def coordinates(titles):
    """{title: (lat, lng)} for linked articles that have coordinates (50 titles per request)."""
    out, titles = {}, sorted(set(titles))
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        q = urllib.parse.urlencode({"action": "query", "prop": "coordinates", "titles": "|".join(chunk), "redirects": 1,
                                    "format": "json", "formatversion": 2, "colimit": "max"})
        try:
            d = json.loads(fetch(f"{WIKI_API}?{q}").decode("utf-8"))
        except Exception as exc:
            log(f"coordinates lookup failed: {exc}")
            continue
        alias = {}
        for kind in ("normalized", "redirects"):
            for r in d.get("query", {}).get(kind, []):
                alias[r["to"]] = alias.get(r["from"], r["from"])
        for p in d.get("query", {}).get("pages", []):
            c = (p.get("coordinates") or [None])[0]
            if c:
                t = p["title"]
                orig = alias.get(t, t)
                out[orig] = out[t] = (c["lat"], c["lon"])
        time.sleep(0.2)
    return out


def korean_titles(titles):
    """{English title: Korean Wikipedia title} from the articles' interlanguage links (50 titles per request).
    Kept in .cache/langlinks.json, so an hourly run only asks about titles it has not seen."""
    path = os.path.join(CACHE_DIR, "langlinks.json")
    known = load_json(path, {})
    todo = sorted({t for t in titles if t not in known})
    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        q = urllib.parse.urlencode({"action": "query", "prop": "langlinks", "lllang": "ko", "lllimit": "max",
                                    "titles": "|".join(chunk), "redirects": 1, "format": "json", "formatversion": 2})
        try:
            d = json.loads(fetch(f"{WIKI_API}?{q}").decode("utf-8"))
        except Exception as exc:
            log(f"Korean title lookup failed: {exc}")
            continue
        alias = {}
        for kind in ("normalized", "redirects"):
            for r in d.get("query", {}).get(kind, []):
                alias[r["to"]] = alias.get(r["from"], r["from"])
        found = {}
        for p in d.get("query", {}).get("pages", []):
            ko = next((ll["title"] for ll in p.get("langlinks") or [] if ll.get("lang") == "ko"), "")
            # "조지아 (국가)" -> "조지아": the brackets only tell Korean Wikipedia's articles apart
            found[alias.get(p["title"], p["title"])] = re.sub(r"\s*\([^)]*\)$", "", ko).strip()
        for t in chunk:
            known[t] = found.get(t, "")
        time.sleep(0.2)
    if todo:
        save_json(path, known)
    return {t: known.get(t, "") for t in titles}


def korean_names(item, ko_titles, limit=12):
    """[(English name as written, Korean name)] for the linked articles of an item and its topic lines."""
    out, seen = [], set()
    for wiki in [item["wiki"]] + item["parents"][::-1]:
        for m in LINK.finditer(wiki):
            title = m.group(1).strip().replace("_", " ")
            shown = (m.group(2) or title).strip()
            ko = ko_titles.get(title, "")
            # "[[Car bomb|on a motorcycle]]": a lower-case link text is a plain phrase, not the article's name
            if shown != title and shown[:1].islower():
                continue
            if ko and shown not in seen and HANGUL_RE.search(ko):
                seen.add(shown)
                out.append((shown if shown == title else f"{shown} ({title})", ko))
    return out[:limit]


HANGUL_RE = re.compile(r"[가-힣]")


def locate(item, coords):
    """Ordered countries of an item and the best point for it, from its links (then its parents').
    The first linked place with coordinates says where it happened: its country goes first."""
    countries, point, place_country = [], None, None
    for wiki in [item["wiki"]] + item["parents"][::-1]:
        for t in links(wiki):
            code = geo.country_of_title(t)
            if not code and t in coords:
                lat, lng = coords[t]
                code = geo.country_at(lat, lng)
                if code and point is None:
                    point, place_country = (lat, lng), code
            if code and code not in countries:
                countries.append(code)
        if countries:
            break
    if place_country and countries[0] != place_country:
        countries.remove(place_country)
        countries.insert(0, place_country)
    return countries, point


def wikipedia_events(days, cache, editorial=None, reviewed_only=False):
    """-> (events, dropped, item count, pending). pending: stories without reviewed text, for the editor;
    with reviewed_only they are held back instead of written by the model."""
    editorial = editorial or {}
    today = dt.datetime.now(dt.timezone.utc).date()
    items, fetched = [], 0
    for k in range(days):
        day = today - dt.timedelta(days=k)
        title = f"Portal:Current_events/{day.year}_{day.strftime('%B')}_{day.day}"
        try:
            raw = fetch(WIKI_RAW.format(urllib.parse.quote(title))).decode("utf-8")
        except Exception as exc:
            log(f"{title}: not available ({exc})")
            continue
        fetched += 1
        for it in parse_day(day.isoformat(), raw):
            it["page"] = title
            items.append(it)
    if not fetched:
        raise RuntimeError("no Wikipedia day page could be read")
    titles = [t for it in items for w in [it["wiki"]] + it["parents"] for t in links(w) if not geo.country_of_title(t)]
    coords = coordinates(titles)
    ko_titles = korean_titles(titles)
    events, dropped, pending = [], [], []
    for it in items:
        text = plain(it["wiki"])
        if len(text) < 25:
            continue
        context = " / ".join(plain(p) for p in it["parents"])[:200]
        countries, point = locate(it, coords)
        names = korean_names(it, ko_titles)
        sid = story_id(it, text)
        ko = editorial.get(sid)
        if ko is None:
            pending.append({"id": sid, "date": it["date"], "section": it["heading"], "text": text, "topic": context,
                            "countries": [[c, geo.ko_name(c)] for c in countries[:3]], "names": names,
                            "page": WIKI_PAGE.format(urllib.parse.quote(it["page"]))})
            if reviewed_only:
                continue
            k = cache.key("wiki", text, context, ",".join(countries[:3]), json.dumps(names, ensure_ascii=False))
            ko = cache.get(k)
            if ko is None:
                try:
                    ko = llm.write_korean(text, context, [(c, geo.ko_name(c)) for c in countries[:3]], names=names)
                except llm.LLMError as exc:
                    dropped.append((text[:80], str(exc)))
                    continue
                cache.put(k, ko)
        if not countries and ko.get("country") and geo.centroid(ko["country"]):
            countries = [ko["country"]]
        if not countries:
            dropped.append((text[:80], "no country"))
            continue
        primary = countries[0]
        lat, lng = point or geo.centroid(primary) or (None, None)
        if lat is None:
            dropped.append((text[:80], f"no coordinates for {primary}"))
            continue
        cat = CATEGORY_OF_HEADING.get(it["heading"], "other")
        if cat == "tech" and SPACE_WORDS.search(text):
            cat = "space"
        events.append(build_event(it, text, ko, cat, countries[:3], primary, lat, lng))
    return events, dropped, len(items), pending


def story_id(it, text):
    return "wiki-" + it["date"].replace("-", "") + "-" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def load_editorial():
    """(editor name, {story id: Korean text}) from pipeline/editorial.json; entries need a Korean title and summary."""
    data = load_json(EDITORIAL_FILE, {})
    stories = {}
    for sid, v in (data.get("stories") or {}).items():
        if isinstance(v, dict) and HANGUL_RE.search(str(v.get("title", ""))) and HANGUL_RE.search(str(v.get("summary", ""))):
            stories[sid] = {k: str(v.get(k) or "").strip() for k in EDITORIAL_KEYS}
            stories[sid]["brief"] = stories[sid]["brief"] or stories[sid]["title"][:14]
            stories[sid]["country"] = stories[sid]["country"].upper()[:2]
    return str(data.get("editor") or "").strip(), stories


def impact(cat, text):
    score = BASE_IMPACT.get(cat, 50)
    m = DEATHS.search(text)
    if m:
        n = int(m.group(1).replace(",", ""))
        score += 6 if n >= 2 else 0
        score += 8 if n >= 20 else 0
        score += 8 if n >= 100 else 0
    return max(10, min(95, score))


def build_event(it, text, ko, cat, countries, primary, lat, lng):
    pts = {}
    for c in countries:
        pts[c] = (lat, lng) if c == primary else geo.centroid(c)
    parties = [{"code": c, "name": geo.ko_name(c), "flag": flag(c), "lat": round(pts[c][0], 4), "lng": round(pts[c][1], 4)}
               for c in countries if pts.get(c)]
    eid = story_id(it, text)
    ev = {
        "id": eid,
        "date": it["date"],
        "time": "",
        "category": cat,
        "type": cat,
        "flags": [flag(c) for c in countries],
        "countryCodes": countries,
        "primaryCountry": primary,
        "title": ko["title"],
        "brief": ko["brief"],
        "place": ko["place"] or geo.ko_name(primary),
        "summary": ko["summary"],
        # the full Korean translation (the panel's 상세 내용); the English original stays for checking
        "details": ko.get("detail") or ko["summary"],
        "originalText": text,
        "impactScore": impact(cat, text),
        "locationName": ko["place"] or geo.ko_name(primary),
        "lat": round(lat, 4),
        "lng": round(lng, 4),
        "parties": parties,
        "arcs": [],
        "sources": [{"name": "위키백과 · 오늘의 사건", "type": "Wikipedia (CC BY-SA 4.0)",
                     "url": WIKI_PAGE.format(urllib.parse.quote(it["page"]))}] + ext_sources(it["wiki"]),
        "tags": [],
        "isWiki": True,
    }
    if len(parties) >= 2:
        a, b = parties[1], parties[0]
        ev["arcs"] = [{"id": f"arc-{eid}", "startLat": a["lat"], "startLng": a["lng"], "endLat": b["lat"], "endLng": b["lng"],
                       "sourceName": a["name"] or a["code"], "targetName": b["name"] or b["code"],
                       "sourceFlag": a["flag"], "targetFlag": b["flag"], "label": ko.get("relation") or "",
                       "relationType": ko.get("relation") or ""}]
    return ev


def write_data_file(events, meta):
    translator = meta.get("translator") or ("local" if llm.is_local() else "api")
    editor = meta.get("editor") or ""
    made_by = {"local": "a local AI model", "api": "an AI model (LLM API)"}.get(translator)
    credit = (f"The Korean text is a machine translation and summary made by {made_by}." if made_by else
              f"The Korean text was written by {editor or 'an editor'} from the English original and checked against it.")
    payload = {"updatedAt": meta["updatedAt"], "source": "Wikipedia: Portal:Current events",
               "sourceUrl": "https://en.wikipedia.org/wiki/Portal:Current_events", "license": "CC BY-SA 4.0",
               "licenseUrl": "https://creativecommons.org/licenses/by-sa/4.0/",
               "note": credit,
               "translator": translator, **({"editor": editor} if translator == "editor" else {}), "events": events}
    old = None
    if os.path.exists(DATA_FILE):
        m = re.search(r"window\.LIVE_NEWS = (\{.*\});\s*$", open(DATA_FILE, encoding="utf-8").read(), re.S)
        old = json.loads(m.group(1)) if m else None
    if old and {k: v for k, v in old.items() if k != "updatedAt"} == {k: v for k, v in payload.items() if k != "updatedAt"}:
        return False
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    body = ("// Generated by pipeline/auto_update.py - do not edit by hand.\n"
            "// Source: Wikipedia \"Portal:Current events\" (https://en.wikipedia.org/wiki/Portal:Current_events), CC BY-SA 4.0.\n"
            f"// {credit}\n"
            "// This file is licensed CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/).\n"
            "window.LIVE_NEWS = " + json.dumps(payload, ensure_ascii=False, indent=1) + ";\n")
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
    os.replace(tmp, DATA_FILE)
    return True


def git_push():
    rel = os.path.relpath(DATA_FILE, ROOT).replace(os.sep, "/")
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console window flashing up from the scheduled task
    run = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, timeout=180, creationflags=hidden)
    run("add", rel)
    # only the data file counts: other staged work stays out of this commit
    if run("diff", "--cached", "--quiet", "--", rel).returncode == 0:
        return "nothing to commit"
    c = run("commit", "-m", "data: auto-update live news from Wikipedia", "--", rel)
    if c.returncode != 0:
        raise RuntimeError("git commit failed: " + (c.stderr or c.stdout)[-300:])
    p = run("push")
    if p.returncode != 0:
        raise RuntimeError("git push failed: " + (p.stderr or p.stdout)[-300:])
    return "pushed"


# --------------------------------------------------------------------------- news RSS -> your server
KO_CATEGORY = [
    ("conflict", "공습 미사일 전쟁 타격 공격 반군 교전 포격 폭격 군사 전투 드론 침공 사살 분쟁 영유권 반격 무기"),
    ("crisis", "지진 홍수 에볼라 재난 폭염 산불 태풍 허리케인 이주민 난민 사고 폭발 감염 가뭄 침수 비상 시위 사망"),
    ("space", "우주 위성 로켓 발사체 달탐사"),
    ("tech", "AI 반도체 인공지능 로봇"),
    ("trade", "증권 관세 금리 환율 기업 경제 무역 수출 투자 주가 증시 시장"),
    ("treaty", "회담 방문 정상 협정 합의 외교 연정 국빈 동맹 총선 대선 선거"),
]


def rss_items(url, limit):
    root = ET.fromstring(fetch(url))
    out = []
    for it in root.findall(".//item")[:limit]:
        title = (it.findtext("title") or "").strip()
        src = (it.findtext("source") or "").strip()
        if src and title.endswith(" - " + src):
            title = title[: -len(" - " + src)]
        desc = re.sub(r"\s+", " ", re.sub(r"<[^<>]*>", " ", html.unescape(it.findtext("description") or ""))).strip()
        if title:
            out.append({"title": title, "source": src or urllib.parse.urlparse(url).netloc, "link": it.findtext("link") or "#",
                        "desc": desc[:300]})
    return out


def rss_to_server(feed, post, limit, cache):
    posted = load_json(os.path.join(CACHE_DIR, "rss_posted.json"), [])
    sent, dropped = 0, []
    for x in rss_items(feed, limit):
        if x["link"] in posted:
            continue
        countries = geo.find_korean(x["title"]) or geo.find_korean(x["desc"])
        non_kr = [c for c in countries if c != "KR"]
        k = cache.key("rss", x["title"])
        ko = cache.get(k)
        if ko is None:
            try:
                ko = llm.write_korean(x["title"], x["desc"][:200], [(c, geo.ko_name(c)) for c in (non_kr or countries)[:3]])
            except llm.LLMError as exc:
                dropped.append((x["title"][:60], str(exc)))
                continue
            cache.put(k, ko)
        primary = (non_kr[0] if non_kr else (countries[0] if countries else "")) or ko.get("country") or ""
        point = geo.centroid(primary) if primary else None
        if not point:
            dropped.append((x["title"][:60], "no country"))
            continue
        codes = [primary] + [c for c in countries if c != primary][:2]
        cat = next((c for c, words in KO_CATEGORY if any(w in x["title"] for w in words.split())), "other")
        payload = {"title": x["title"], "brief": ko["brief"], "place": ko["place"], "category": cat,
                   "primaryCountry": primary, "countryCodes": codes, "lat": point[0], "lng": point[1],
                   "summary": ko["summary"], "impactScore": BASE_IMPACT.get(cat, 50),
                   "sources": [{"name": x["source"], "type": "Press", "url": x["link"]}]}
        if len(codes) >= 2 and geo.centroid(codes[1]):
            o = geo.centroid(codes[1])
            payload["parties"] = [{"code": c, "name": geo.ko_name(c), "lat": geo.centroid(c)[0], "lng": geo.centroid(c)[1]}
                                  for c in codes if geo.centroid(c)]
            payload["arcs"] = [{"startLat": o[0], "startLng": o[1], "endLat": point[0], "endLng": point[1],
                                "sourceName": geo.ko_name(codes[1]), "targetName": geo.ko_name(primary),
                                "label": ko.get("relation") or ""}]
        headers = {"Content-Type": "application/json"}
        if os.environ.get("SPINNING_NEWS_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["SPINNING_NEWS_TOKEN"]
        req = urllib.request.Request(post.rstrip("/") + "/api/events", data=json.dumps(payload).encode("utf-8"), headers=headers)
        try:
            urllib.request.urlopen(req, timeout=15).read()
        except Exception as exc:
            raise RuntimeError(f"posting to {post} failed: {exc}")
        posted.append(x["link"])
        sent += 1
    save_json(os.path.join(CACHE_DIR, "rss_posted.json"), posted[-500:])
    return sent, dropped


# --------------------------------------------------------------------------- main
def selftest():
    """One sample story through the configured model: checks the key, the model name and the answer format."""
    print(f"model: {llm.BACKEND} / {llm.MODEL}", flush=True)
    missing = llm.problem()
    if missing:
        print(f"not ready: {missing}")
        return 2
    sample = ("The International Criminal Court begins the trial of Rodrigo Duterte, who is facing three counts of "
              "crimes against humanity in connection with his war on drugs. Duterte pleads not guilty to all charges.")
    started = time.monotonic()
    try:
        ko = llm.write_korean(sample, "International Criminal Court investigation in the Philippines",
                              [("NL", geo.ko_name("NL")), ("PH", geo.ko_name("PH"))],
                              names=[("International Criminal Court", "국제형사재판소"), ("Rodrigo Duterte", "로드리고 두테르테")])
    except llm.LLMError as exc:
        print(f"FAILED: {exc}")
        return 2
    print(json.dumps(ko, ensure_ascii=False, indent=1))
    print(f"OK in {time.monotonic() - started:.1f}s")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Spinning News automatic news update (rules + a local model or an LLM API).")
    ap.add_argument("--source", choices=["wikipedia", "rss"], default="wikipedia")
    ap.add_argument("--days", type=int, default=7, help="Wikipedia: how many recent days to include (default 7, at most 7)")
    ap.add_argument("--push", action="store_true", help="Wikipedia: commit and push data/live-news.js when it changed")
    ap.add_argument("--feed", help="RSS: the feed URL")
    ap.add_argument("--post", default=os.environ.get("SPINNING_NEWS_URL", "http://localhost:8080"), help="RSS: your server")
    ap.add_argument("--limit", type=int, default=15, help="RSS: items per run")
    ap.add_argument("--llm", choices=llm.BACKENDS, help="who writes the Korean text: ollama (local, default), "
                    "openai (any OpenAI-compatible API) or anthropic (Claude API); env SPINNING_NEWS_LLM")
    ap.add_argument("--model", help="model name for that backend; env SPINNING_NEWS_MODEL")
    ap.add_argument("--reviewed-only", action="store_true",
                    default=os.environ.get("SPINNING_NEWS_REVIEWED_ONLY", "").lower() in ("1", "true", "yes"),
                    help="Wikipedia: publish only stories with reviewed text in pipeline/editorial.json (no model "
                         "is called); env SPINNING_NEWS_REVIEWED_ONLY=1")
    ap.add_argument("--selftest", action="store_true",
                    help="ask the configured model to write one sample story and print it; nothing is written")
    args = ap.parse_args(argv)
    llm.configure(args.llm, args.model)
    if args.selftest:
        return selftest()

    started = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    status = {"source": args.source, "startedAt": started.isoformat(), "ok": False, "llm": llm.BACKEND, "model": llm.MODEL}
    cache = Cache("llm.json")
    try:
        reviewed_only = args.reviewed_only and args.source == "wikipedia"
        missing = "" if reviewed_only else llm.problem()
        if missing:
            raise RuntimeError(missing)
        if args.source == "rss":
            if not args.feed:
                raise RuntimeError("--feed is required with --source rss")
            sent, dropped = rss_to_server(args.feed, args.post, args.limit, cache)
            status.update(ok=True, posted=sent, dropped=len(dropped), droppedSamples=dropped[:5])
            log(f"rss: posted {sent}, dropped {len(dropped)}")
        else:
            editor, editorial = load_editorial()
            events, dropped, total, pending = wikipedia_events(max(1, min(args.days, 7)), cache, editorial, reviewed_only)
            save_json(PENDING_FILE, pending)
            status.update(reviewedOnly=reviewed_only, reviewed=sum(1 for e in events if e["id"] in editorial),
                          pending=len(pending))
            blocked = set()
            if os.path.exists(BLOCKLIST_FILE):
                blocked = {ln.split("#")[0].strip() for ln in open(BLOCKLIST_FILE, encoding="utf-8")} - {""}
            if blocked:
                status["blocked"] = sum(1 for e in events if e["id"] in blocked)
                events = [e for e in events if e["id"] not in blocked]
            events.sort(key=lambda e: (e["date"], e["impactScore"]), reverse=True)
            events = events[:MAX_EVENTS]
            status.update(items=total, events=len(events), dropped=len(dropped), droppedSamples=dropped[:5])
            if len(events) < MIN_EVENTS:
                raise RuntimeError(f"only {len(events)} usable stories (minimum {MIN_EVENTS}); keeping the previous data")
            if total and len(dropped) / total > MAX_DROP_RATIO:
                raise RuntimeError(f"{len(dropped)} of {total} stories dropped; keeping the previous data")
            all_reviewed = bool(events) and all(e["id"] in editorial for e in events)
            changed = write_data_file(events, {"updatedAt": started.isoformat(),
                                               **({"translator": "editor", "editor": editor} if all_reviewed else {})})
            status["dataChanged"] = changed
            if args.push:
                # also commits a file an earlier run without --push wrote but did not commit
                status["push"] = git_push()
            status["ok"] = True
            log(f"wikipedia: {len(events)} stories from {total} items ({status['reviewed']} reviewed, "
                f"{len(pending)} waiting for review{', held' if reviewed_only else ''}), dropped {len(dropped)}, "
                f"data {'updated' if changed else 'unchanged'}{', ' + status['push'] if args.push else ''}")
    except Exception as exc:
        status["error"] = str(exc)
        log(f"ERROR: {exc}")
    finally:
        cache.save()
        status["finishedAt"] = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
        save_json(STATUS_FILE, status)
    return 0 if status["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
