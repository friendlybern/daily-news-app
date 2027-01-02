#!/usr/bin/env python3
"""Zero-dependency regional defense news fetcher (Google News RSS + Direct Feeds -> news.json)."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import logging
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

ATOM_NS = "http://www.w3.org/2005/Atom"
DC_DATE_TAG = "{http://purl.org/dc/elements/1.1/}date"
CONTENT_ENCODED_TAG = "{http://purl.org/rss/1.0/modules/content/}encoded"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
}

DEFENSE_QUERY_TERMS = (
    '("RMAF" OR "TUDM" OR "TLDM" OR "ATM" OR "MINDEF" OR "TNI" OR "TNI-AL" OR "TNI-AU" '
    '("MAF" OR "RMN" OR "MMEA" OR "MLEA" OR OR "MALAYSIA" OR "INDONESIA"  '
    'OR "TNI-AD" OR "BAKAMLA" OR "SAF" OR "RSN" OR "RSAF" OR "AFP" OR "ANKA-S" OR "ANKA" '
    'OR "LCS" OR "FA-50M" OR "PASKAL" OR "GGK" OR "South China Sea" OR "Natuna" '
    'OR "submarine" OR "frigate" OR "radar" OR "surveillance" OR "UAV" OR "electronic warfare")'
)


def gnews_url(query: str, hl: str = "en-MY", gl: str = "MY", ceid: str = "MY:en") -> str:
    return f"https://news.google.com/rss/search?q={quote_plus(query)}&hl={hl}&gl={gl}&ceid={ceid}"


SOURCES: list[dict[str, str]] = [
    # Grouped Google News RSS feeds covering all regional outlets (5-day window)
    {
        "name": "GNews: MY English & Business Outlets",
        "url": gnews_url(
            f"(site:nst.com.my OR site:thestar.com.my OR site:malaymail.com OR site:malaysiakini.com "
            f"OR site:freemalaysiatoday.com OR site:thesun.my OR site:theedgemalaysia.com OR site:theborneopost.com) "
            f"{DEFENSE_QUERY_TERMS} when:5d"
        ),
        "type": "news",
    },
    {
        "name": "GNews: MY Malay & Broadcast Outlets",
        "url": gnews_url(
            f"(site:bernama.com OR site:bharian.com.my OR site:hmetro.com.my OR site:sinarharian.com.my "
            f"OR site:kosmo.com.my OR site:astroawani.com) {DEFENSE_QUERY_TERMS} when:5d"
        ),
        "type": "news",
    },
    {
        "name": "GNews: SG & Global Wires",
        "url": gnews_url(
            f"(site:straitstimes.com OR site:channelnewsasia.com OR site:reuters.com) "
            f"{DEFENSE_QUERY_TERMS} when:5d",
            hl="en-SG",
            gl="SG",
            ceid="SG:en",
        ),
        "type": "news",
    },
    {
        "name": "GNews: Indonesia Outlets",
        "url": gnews_url(
            f"(site:antaranews.com OR site:thejakartapost.com OR site:kompas.com "
            f"OR site:sindonews.com OR site:cnbcindonesia.com) {DEFENSE_QUERY_TERMS} when:5d",
            hl="en-ID",
            gl="ID",
            ceid="ID:en",
        ),
        "type": "news",
    },
    {
        "name": "GNews: TH, VN & PH Outlets",
        "url": gnews_url(
            f"(site:bangkokpost.com OR site:vnexpress.net OR site:rappler.com OR site:inquirer.net) "
            f"{DEFENSE_QUERY_TERMS} when:5d",
            hl="en-SG",
            gl="SG",
            ceid="SG:en",
        ),
        "type": "news",
    },
    # Trusted defense feeds (two-gate SEA filter stays active)
    {"name": "Indo-Pacific Defense FORUM", "url": "https://ipdefenseforum.com/feed/", "type": "trusted_defense"},
    {"name": "Naval News", "url": "https://www.navalnews.com/feed/", "type": "trusted_defense"},
    {"name": "Defense News", "url": "https://www.defensenews.com/arc/outboundfeeds/rss/?outputType=xml", "type": "trusted_defense"},
    {"name": "USNI News", "url": "https://news.usni.org/feed", "type": "trusted_defense"},
    {"name": "Breaking Defense", "url": "https://breakingdefense.com/feed/", "type": "trusted_defense"},
]

STRONG_TERMS: tuple[str, ...] = (
    # MAF / ATM & units
    "maf", "angkatan tentera malaysia", "mindef", "kementerian pertahanan",
    "51 RAD", "Rejimen ke-51 Artileri Diraja", "52 RAD", "Rejimen ke-52 Artileri Diraja", "ASTROS", "AVIBRAS ASTROS", 
    "61 RAD", "ARTHUR", "53 RAD", "NAVAL STRIKE MISSILE COASTAL DEFENCE SYSTEM",
    "tdm", "tentera darat malaysia", "10 briged para", "10th parachute brigade",
    "air defence radar", "gm400a", "gm403", "3D AESA radar", "TPS-77 MMR", "RAT-31DL" "SKYGUARD",  
    "ggk", "grup gerak khas", "ssg", "ramd", "rmr", "rr", "rar", "kad", "rac",
    "rmn", "atmaca", "K-SAAM",
    "rad", "ada", "putd", "wataniah", "pt-91m", "pendekar", "av8", "gempita",
    "adnan", "astros ii", "mlrs", "mrls", "starstreak", "igla", "jernas",
    "tldm", "rmn", "tentera laut diraja malaysia", "paskal", "scorpene",
    "maharaja lela", "lcs", "lms", "lumut", "sepanggar", "mmea", "apmm",
    "tudm", "rmaf", "tentera udara diraja malaysia", "paskau", "su-30mkm",
    "f/a-18d", "fa-50m", "a400m", "anka-s", "anka", "atr 72 mpa", "gm400", "tps-77",
    # Regional defense & flashpoints
    "tni", "tni-al", "tni-au", "tni-ad", "bakamla", "kemhan", "alutsista",
    "saf", "rsn", "rsaf", "afp", "rta", "rtn", "south china sea", "natuna",
    "spratly", "malacca strait", "bashi channel", "fpda", "malindo",
    "keris strike", "cobra gold", "balikatan", "super garuda shield",
    "electronic warfare", "air defence", "air defense", "submarine", "frigate", "labuan",
)

WEAK_TERMS: tuple[str, ...] = (
    "radar", "patrol", "maritime", "exercise", "drill", "deployment",
    "procurement", "contract", "base", "command", "security", "coast guard",
    "surveillance", "drone", "uav", "missile", "vessel", "fleet", "uas", "male uas",
)

SEA_GEO_TERMS: tuple[str, ...] = (
    "southeast asia", "asean", "malaysia", "indonesia", "singapore",
    "philippines", "thailand", "vietnam", "brunei", "myanmar", "cambodia",
    "laos", "timor-leste", "south china sea", "natuna", "spratly",
    "sabah", "sarawak", "johor", "penang", "labuan", "malacca", "sulawesi",
    "mindanao", "luzon", "malindo", "fpda",
)

NOISE_PENALTY_TERMS: tuple[str, ...] = (
    "super league", "sea games", "concert", "bts", "tourism", "palm oil",
    "halal", "haze", "remission", "box office", "crypto", "stock market",
    "traffic jam", "scam ring", "drug", "scandal", "guilty", "smuggling",
    "arrests", "manhunt",
)

AMBIGUOUS_ACRONYMS: set[str] = {"ada", "rac", "lcs", "ssg", "rar", "mlrs", "mrls"}

# Pre-compiled word-boundary patterns
STRONG_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (term, re.compile(rf"\b{re.escape(term)}\b")) for term in STRONG_TERMS
]
WEAK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (term, re.compile(rf"\b{re.escape(term)}\b")) for term in WEAK_TERMS
]
SEA_GEO_PATTERNS: list[re.Pattern[str]] = [
    re.compile(rf"\b{re.escape(term)}\b") for term in SEA_GEO_TERMS
]
NOISE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (term, re.compile(rf"\b{re.escape(term)}\b")) for term in NOISE_PENALTY_TERMS
]

TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")
SUFFIX_RE = re.compile(r"\s+-\s+[^-]{2,50}$")
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")
BARE_AMP_RE = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)")


def clean_text(raw: str) -> str:
    txt = TAG_RE.sub(" ", raw or "")
    txt = html.unescape(txt)
    return WHITESPACE_RE.sub(" ", txt).strip()


def normalize_title_key(title: str) -> str:
    base = SUFFIX_RE.sub("", title.lower())
    return NON_ALNUM_RE.sub(" ", base).strip()


def parse_published_utc(raw_date: str) -> dt.datetime | None:
    text = (raw_date or "").strip()
    if not text:
        return None

    parsed: dt.datetime | None = None
    try:
        parsed = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        pass

    if parsed is None:
        iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
        try:
            parsed = dt.datetime.fromisoformat(iso_candidate)
        except ValueError:
            return None

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def sanitize_xml(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    text = CTRL_CHAR_RE.sub("", text)
    return BARE_AMP_RE.sub("&amp;", text)


def parse_entries(xml_text: str, fallback_source: str) -> list[dict[str, str]]:
    root = ET.fromstring(xml_text)
    entries: list[dict[str, str]] = []

    for item in root.findall(".//item"):
        link_el = item.find("link")
        link = (link_el.text or "" if link_el is not None else "").strip()
        if not link and link_el is not None:
            link = (link_el.attrib.get("href") or "").strip()

        pub = (item.findtext("pubDate") or item.findtext(DC_DATE_TAG) or "").strip()
        source_el = item.find("source")
        publisher = (source_el.text or "").strip() if source_el is not None else ""

        entries.append({
            "title": (item.findtext("title") or "").strip(),
            "summary": (item.findtext("description") or item.findtext(CONTENT_ENCODED_TAG) or "").strip(),
            "link": link,
            "published": pub,
            "publisher": publisher or fallback_source,
        })

    for entry in root.findall(f".//{{{ATOM_NS}}}entry"):
        link = ""
        for link_el in entry.findall(f"{{{ATOM_NS}}}link"):
            rel = (link_el.attrib.get("rel") or "alternate").lower()
            href = (link_el.attrib.get("href") or "").strip()
            if href and rel in ("alternate", ""):
                link = href
                break
            if href and not link:
                link = href

        pub = (
            entry.findtext(f"{{{ATOM_NS}}}updated")
            or entry.findtext(f"{{{ATOM_NS}}}published")
            or ""
        ).strip()

        entries.append({
            "title": (entry.findtext(f"{{{ATOM_NS}}}title") or "").strip(),
            "summary": (
                entry.findtext(f"{{{ATOM_NS}}}summary")
                or entry.findtext(f"{{{ATOM_NS}}}content")
                or ""
            ).strip(),
            "link": link,
            "published": pub,
            "publisher": fallback_source,
        })

    return entries


def is_html_challenge(raw: bytes, content_type: str) -> bool:
    head = raw[:400].lstrip().lower()
    return (
        head.startswith(b"<!doctype html")
        or head.startswith(b"<html")
        or (
            "text/html" in content_type
            and b"<rss" not in head
            and b"<feed" not in head
            and b"<rdf" not in head
        )
    )


def fetch_entries(source: dict[str, str], timeout: int = 20) -> list[dict[str, str]]:
    name = source["name"]
    req = urllib.request.Request(source["url"], headers=HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            ctype = (resp.headers.get("Content-Type") or "").lower()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logging.warning("Source unavailable: %s (%s)", name, exc)
        return []

    if is_html_challenge(raw, ctype):
        logging.warning("Skipped HTML/challenge response: %s", name)
        return []

    try:
        return parse_entries(sanitize_xml(raw), fallback_source=name)
    except ET.ParseError as exc:
        logging.warning("Feed XML parse error: %s (%s)", name, exc)
        return []


def score_article(
    title: str,
    summary: str,
    source_type: str,
    has_sea: bool,
) -> tuple[float, int, list[str]]:
    t_low = title.lower()
    s_low = summary.lower()
    combined = f"{t_low} {s_low}"
    has_anchor = has_sea or source_type == "trusted_defense"

    score = 0.0
    strong_hits = 0
    matched: list[str] = []

    for term, pat in STRONG_PATTERNS:
        if term in AMBIGUOUS_ACRONYMS and not has_anchor:
            continue
        if pat.search(t_low):
            score += 4.0
            strong_hits += 1
            matched.append(f"S:{term}")
        elif pat.search(s_low):
            score += 2.5
            strong_hits += 1
            matched.append(f"s:{term}")

    weak_score = 0.0
    for term, pat in WEAK_PATTERNS:
        if pat.search(t_low):
            weak_score += 1.0
            matched.append(f"W:{term}")
        elif pat.search(s_low):
            weak_score += 0.5
            matched.append(f"w:{term}")
    score += min(weak_score, 2.0)

    if source_type != "trusted_defense" and strong_hits == 0:
        return 0.0, 0, matched

    for term, pat in NOISE_PATTERNS:
        if pat.search(combined):
            score -= 3.0
            matched.append(f"-N:{term}")

    return score, strong_hits, matched


def passes_filter(source_type: str, has_sea: bool, score: float, strong_hits: int) -> bool:
    if not has_sea:
        return False
    if source_type == "trusted_defense":
        return score >= 1.0
    return score >= 4.0 and strong_hits >= 1


def collect_articles(
    sources: list[dict[str, str]],
    max_age_days: int = 5,
    now_utc: dt.datetime | None = None,
) -> list[dict[str, Any]]:
    reference_now = now_utc or dt.datetime.now(dt.timezone.utc)
    cutoff = reference_now - dt.timedelta(days=max_age_days)

    records: list[tuple[dt.datetime, dict[str, Any]]] = []
    seen_links: set[str] = set()
    seen_titles: set[str] = set()

    for source in sources:
        name = source["name"]
        stype = source.get("type", "news")
        logging.info("Fetching %s (%s)", name, stype)

        entries = fetch_entries(source)
        kept = 0

        for entry in entries:
            title = clean_text(entry.get("title", ""))
            summary = clean_text(entry.get("summary", ""))
            link = (entry.get("link") or "").strip()
            title_key = normalize_title_key(title)

            if not title or not link or link in seen_links or (title_key and title_key in seen_titles):
                continue

            pub_dt = parse_published_utc(entry.get("published") or "")
            if pub_dt is None or pub_dt < cutoff:
                continue

            combined = f"{title} {summary}".lower()
            has_sea = any(pat.search(combined) for pat in SEA_GEO_PATTERNS)
            score, strong_hits, matched = score_article(title, summary, stype, has_sea)

            if not passes_filter(stype, has_sea, score, strong_hits):
                continue

            seen_links.add(link)
            if title_key:
                seen_titles.add(title_key)
            kept += 1
            records.append((
                pub_dt,
                {
                    "title": title,
                    "summary": summary[:320],
                    "link": link,
                    "source": entry.get("publisher") or name,
                    "feed": name,
                    "published": pub_dt.isoformat(),
                    "score": score,
                    "matched": matched[:8],
                },
            ))

        logging.info("%s: %d military items kept", name, kept)

    records.sort(key=lambda pair: (pair[0], pair[1]["score"]), reverse=True)
    return [article for _, article in records]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch and rank regional defense RSS news.")
    parser.add_argument("-o", "--output", type=Path, default=Path("news.json"), help="Output JSON path")
    parser.add_argument("-n", "--limit", type=int, default=80, help="Max articles to write")
    parser.add_argument(
        "-d",
        "--days",
        type=int,
        default=5,
        help="Only include articles published within the last N days",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    now_utc = dt.datetime.now(dt.timezone.utc)
    items = collect_articles(SOURCES, max_age_days=max(0, args.days), now_utc=now_utc)
    payload = {
        "updated_at": now_utc.isoformat(),
        "cutoff_days": max(0, args.days),
        "count": len(items),
        "articles": items[: max(0, args.limit)],
    }
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info("Wrote %d articles to %s", len(payload["articles"]), args.output)


if __name__ == "__main__":
    main()
