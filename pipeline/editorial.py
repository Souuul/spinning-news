#!/usr/bin/env python3
"""
SPINNING NEWS - reviewed Korean text (pipeline/editorial.json)

An editor (a person, or an AI that checks each story against the English original) writes the
Korean text of the Wikipedia stories; auto_update.py uses it instead of a model's text, and with
--reviewed-only publishes only these stories.

  python pipeline/editorial.py pending           stories that still need Korean text (from logs/pending.json)
  python pipeline/editorial.py add NEW.json      check new entries ({story id: {...}}) and merge them in
  python pipeline/editorial.py check             check every entry already in editorial.json
  python pipeline/editorial.py prune [--days 14] drop entries for stories older than that

An entry: {"title": headline <= 40 chars, "brief": map label <= 14, "summary": <= 90,
           "detail": full Korean translation <= 300, "place": most specific place, "relation": 2-6 chars
           when two or more countries are listed, else "", "country": ISO code only when none is listed}
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import llm  # noqa: E402  (the same Korean checks as the model's answers)

EDITORIAL_FILE = os.path.join(HERE, "editorial.json")
PENDING_FILE = os.path.join(HERE, "logs", "pending.json")
FIELDS = ("title", "brief", "summary", "detail", "place", "relation", "country")
LIMITS = {"title": 40, "brief": 14, "summary": 90, "detail": 300, "place": 30, "relation": 12}
HANGUL = re.compile(r"[가-힣]")
ID = re.compile(r"wiki-(\d{8})-[0-9a-f]{8}")


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(data):
    tmp = EDITORIAL_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, EDITORIAL_FILE)


def problems(sid, entry, pending=None):
    """What is wrong with one entry ([] when it is fine). pending: its pending.json record, if known."""
    out = []
    if not ID.fullmatch(sid):
        out.append("id is not a story id (wiki-YYYYMMDD-xxxxxxxx)")
    if not isinstance(entry, dict):
        return out + ["entry is not an object"]
    for k in FIELDS:
        if k in entry and not isinstance(entry[k], str):
            out.append(f"{k} is not text")
    text = {k: str(entry.get(k) or "").strip() for k in FIELDS}
    for k in ("title", "brief", "summary", "detail"):
        if not HANGUL.search(text[k]):
            out.append(f"{k} is missing or not Korean")
    for k, limit in LIMITS.items():
        if len(text[k]) > limit:
            out.append(f"{k} is {len(text[k])} characters (at most {limit})")
        flaw = llm._flaw(text[k])
        if flaw:
            out.append(f"{k}: {flaw}")
    if text["title"].endswith("."):
        out.append("title ends with a period")
    if text["country"] and not re.fullmatch(r"[A-Z]{2}", text["country"]):
        out.append("country is not an ISO 3166-1 alpha-2 code")
    if pending is not None:
        if len(pending.get("countries") or []) >= 2 and not text["relation"]:
            out.append("relation is empty although two countries are listed")
        if not pending.get("countries") and not text["country"]:
            out.append("no country is listed: set country")
    return out


def cmd_pending(_args):
    pending = load(PENDING_FILE, [])
    stories = load(EDITORIAL_FILE, {}).get("stories", {})
    todo = [p for p in pending if p["id"] not in stories]
    print(json.dumps(todo, ensure_ascii=False, indent=1))
    print(f"{len(todo)} stories need Korean text", file=sys.stderr)


def cmd_add(args):
    new = load(args.file, None)
    if not isinstance(new, dict):
        sys.exit(f"{args.file}: expected a JSON object of {{story id: entry}}")
    pending = {p["id"]: p for p in load(PENDING_FILE, [])}
    bad = {sid: problems(sid, e, pending.get(sid)) for sid, e in new.items()}
    bad = {sid: p for sid, p in bad.items() if p}
    for sid, p in bad.items():
        print(f"REJECTED {sid}: " + "; ".join(p))
    data = load(EDITORIAL_FILE, {"editor": args.editor, "stories": {}})
    data["editor"] = data.get("editor") or args.editor
    stories = data.setdefault("stories", {})
    added = 0
    for sid, e in new.items():
        if sid in bad:
            continue
        stories[sid] = {k: str(e.get(k) or "").strip() for k in FIELDS}
        stories[sid]["country"] = stories[sid]["country"].upper()
        added += 1
    save(data)
    print(f"added or updated {added}, rejected {len(bad)}, total {len(stories)}")
    sys.exit(1 if bad else 0)


def cmd_check(_args):
    stories = load(EDITORIAL_FILE, {}).get("stories", {})
    pending = {p["id"]: p for p in load(PENDING_FILE, [])}
    n = 0
    for sid, e in stories.items():
        p = problems(sid, e, pending.get(sid))
        if p:
            n += 1
            print(f"{sid}: " + "; ".join(p))
    print(f"{len(stories)} entries, {n} with problems")
    sys.exit(1 if n else 0)


def cmd_prune(args):
    data = load(EDITORIAL_FILE, {})
    stories = data.get("stories", {})
    cutoff = (dt.date.today() - dt.timedelta(days=args.days)).strftime("%Y%m%d")
    def story_day(sid):  # an id that is not a story id is kept
        m = ID.fullmatch(sid)
        return m.group(1) if m else "99999999"

    keep = {sid: e for sid, e in stories.items() if story_day(sid) >= cutoff}
    if len(keep) != len(stories):
        data["stories"] = keep
        save(data)
    print(f"removed {len(stories) - len(keep)}, kept {len(keep)}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Reviewed Korean text for Spinning News stories.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pending", help="print the stories that still need Korean text").set_defaults(fn=cmd_pending)
    a = sub.add_parser("add", help="check new entries and merge them into editorial.json")
    a.add_argument("file")
    a.add_argument("--editor", default="편집자", help="editor name for a new editorial.json (default 편집자)")
    a.set_defaults(fn=cmd_add)
    sub.add_parser("check", help="check every entry").set_defaults(fn=cmd_check)
    p = sub.add_parser("prune", help="drop entries for old stories")
    p.add_argument("--days", type=int, default=14)
    p.set_defaults(fn=cmd_prune)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
