"""Small client for a local Ollama model that writes the Korean text for a story.

The model only writes text (headline, map label, summary, relation, place) and, when the rules found
no country, guesses one. Where a story happens and its category come from rules in the pipeline.
"""
import json
import os
import re
import urllib.request

OLLAMA_URL = os.environ.get("SPINNING_NEWS_OLLAMA", "http://127.0.0.1:11434").rstrip("/")
MODEL = os.environ.get("SPINNING_NEWS_MODEL", "qwen3:8b")
HANGUL = re.compile(r"[가-힣]")
# scripts a Korean answer should never contain (the model sometimes slips into Thai, Cyrillic, ...)
FOREIGN = re.compile(r"[Ͱ-ϿЀ-ӿ֐-׿؀-ۿऀ-෿฀-๿぀-ヿ]")
PROMPT_VERSION = "3"
# a Korean word that runs straight into Latin letters ("에스투디아nte스") is a half-done transliteration
MIXED = re.compile(r"[가-힣][A-Za-z]{2,}")

SYSTEM = """You write Korean text for one news item on a 3D globe news map. Use only the facts in the given text; never add facts.
Fields:
- title: a Korean news headline, at most 40 characters.
- brief: a very short Korean label for the map, at most 14 characters, a noun phrase without quotes (e.g. "후티, 제다 항구 타격").
- summary: one or two Korean sentences, at most 90 characters in total.
- place: the most specific place in the text (city, region, sea) in Korean, or the country name in Korean.
Names: use the Korean country names given in the input exactly. For people, parties, organisations and small
places, use the usual Korean spelling only when you are sure of it; otherwise keep the original Latin spelling
(e.g. "Awami League", "Zajira"). Write only Korean (Hangul), Latin letters, digits and punctuation.
- relation: when two countries are involved, a 2-6 character Korean label for their relation (e.g. "군사 대치", "정상 방문", "병력 파견"); otherwise "".
- country: ISO 3166-1 alpha-2 code of the country where the event happens, or "" if no single country fits."""

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "brief": {"type": "string"},
        "summary": {"type": "string"},
        "place": {"type": "string"},
        "relation": {"type": "string"},
        "country": {"type": "string"},
    },
    "required": ["title", "brief", "summary", "place", "relation", "country"],
}


class LLMError(Exception):
    pass


def available():
    try:
        tags = json.loads(urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5).read().decode("utf-8"))
        return any(m.get("name", "").split(":")[0] == MODEL.split(":")[0] and m.get("name") in (MODEL, MODEL + ":latest")
                   for m in tags.get("models", []))
    except Exception:
        return False


def _clip(text, limit):
    text = re.sub(r"\s+", " ", str(text or "")).strip().strip("\"'“”‘’")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def write_korean(text, context="", countries=(), timeout=180):
    """-> dict(title, brief, summary, place, relation, country). countries: [(code, korean_name)].
    Asks once more (a little less deterministic) when the first answer is unusable; raises LLMError after that."""
    try:
        return _ask(text, context, countries, 0.0, timeout)
    except LLMError:
        return _ask(text, context, countries, 0.4, timeout)


def _ask(text, context, countries, temperature, timeout):
    prompt = f"Text: {text}\n"
    if context:
        prompt += f"Topic: {context}\n"
    if countries:
        prompt += "Countries (ISO code = Korean name): " + ", ".join(f"{c} = {n}" if n else c for c, n in countries) + "\n"
    body = {"model": MODEL, "stream": False, "think": False, "format": SCHEMA,
            "options": {"temperature": temperature, "num_ctx": 2048},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]}
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        resp = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8"))
        d = json.loads(resp["message"]["content"])
    except Exception as exc:
        raise LLMError(f"model call failed: {exc}")
    out = {
        "title": _clip(d.get("title"), 60),
        "brief": _clip(d.get("brief"), 18),
        "summary": _clip(d.get("summary"), 140),
        "place": _clip(d.get("place"), 30),
        "relation": _clip(d.get("relation"), 12),
        "country": str(d.get("country") or "").strip().upper()[:2],
    }
    # a usable answer is Korean and complete; anything else is dropped by the caller
    for key in ("title", "brief", "summary"):
        if not out[key] or not HANGUL.search(out[key]):
            raise LLMError(f"unusable {key}: {out[key]!r}")
    for key in ("title", "brief", "summary", "place", "relation"):
        if FOREIGN.search(out[key]):
            raise LLMError(f"foreign script in {key}: {out[key]!r}")
        if MIXED.search(out[key]):
            raise LLMError(f"half-transliterated word in {key}: {out[key]!r}")
    if not re.fullmatch(r"[A-Z]{2}", out["country"]):
        out["country"] = ""
    return out
