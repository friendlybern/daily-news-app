#!/usr/bin/env python3
"""Zero-dependency regional defense news fetcher (Direct RSS + Google News RSS -> news.json)."""

from __future__ import annotations

import datetime as dt
import html
import json
import logging
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
}


def gnews_url(query: str, hl: str = "en-MY", gl: str = "MY", ceid: str = "MY:en") -> str:
    return (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(query)}&hl={hl}&gl={gl}&ceid={ceid}"
    )


SOURCES: list[dict[str, Any]] = [
    # Google News RSS search feeds (bypasses direct WAF/403 XML blocks for MY/ID/regional outlets)
    {
        "name": "GNews: MY/ID Defense Wires",
        "url": gnews_url(
            '(site:nst.com.my OR site:bernama.com OR site:antaranews.com OR site:thestar.com.my) '
            '("RMAF" OR "TUDM" OR "TLDM" OR "ATM" OR "TNI" OR "ANKA-S" OR "MINDEF") when:14d'
        ),
        "type": "news",
    },
    {
        "name": "GNews: Regional Defense Portals",
        "url": gnews_url(
            '(site:defencesecurityasia.com OR site:malaysiandefence.com OR site:thesun.my OR site:malaymail.com) '
            '("RMAF" OR "ANKA" OR "LCS" OR "FA-50M" OR "MINDEF" OR "PASKAL" OR "GGK") when:14d'
        ),
        "type": "trusted_defense",
    },
    {
        "name": "GNews: SEA Maritime & EW",
        "url": gnews_url(
            '("South China Sea" OR "Natuna" OR "Labuan" OR "Lumut" OR "Sepanggar") '
            '("radar" OR "surveillance" OR "UAV" OR "frigate" OR "electronic warfare" OR "submarine") when:14d'
        ),
        "type": "trusted_defense",
    },
    # Official & regional wires
    {"name": "ANTARA News (Latest)", "url": "https://en.antaranews.com/rss/latest-news.xml", "type": "news"},
    {"name": "ANTARA News (World)", "url": "https://en.antaranews.com/rss/world.xml", "type": "news"},
    {"name": "ANTARA ID (ASEAN)", "url": "https://www.antaranews.com/rss/dunia-asean.xml", "type": "news"},
    {"name": "BERNAMA (EN)", "url": "https://www.bernama.com/en/rssfeed.php", "type": "news"},
    # Trusted defense feeds (two-gate SEA filter stays active)
    {"name": "Indo-Pacific Defense FORUM", "url": "https://ipdefenseforum.com/feed/", "type": "trusted_defense"},
    {"name": "Naval News", "url": "https://www.navalnews.com/feed/", "type": "trusted_defense"},
    {"name": "Defense News", "url": "https://www.defensenews.com/arc/outboundfeeds/rss/?outputType=xml", "type": "trusted_defense"},
    {"name": "USNI News", "url": "https://news.usni.org/feed", "type": "trusted_defense"},
    {"name": "Breaking Defense", "url": "https://breakingdefense.com/feed/", "type": "trusted_defense"},

    # Outlets to verify in-browser before enabling (often 404/403 or HTML-challenged on GitHub runners)
    {"name": "The Straits Times", "url": "https://www.straitstimes.com/RSS-Feeds", "type": "news"},
    {"name": "Channel NewsAsia", "url": "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml", "type": "news"},
    {"name": "The Star", "url": "https://www.thestar.com.my/RSS", "type": "news"},
    {"name": "New Straits Times", "url": "https://www.nst.com.my/rss", "type": "news"},
    {"name": "Berita Harian", "url": "https://www.bharian.com.my/rss", "type": "news"},
    {"name": "Harian Metro", "url": "https://www.hmetro.com.my/rss", "type": "news"},
    {"name": "Sinar Harian", "url": "https://www.sinarharian.com.my/rss", "type": "news"},
    {"name": "Kosmo!", "url": "https://www.kosmo.com.my/feed/", "type": "news"},
    {"name": "Malay Mail", "url": "https://www.malaymail.com/feed/rss", "type": "news"},
    {"name": "Malaysiakini", "url": "https://www.malaysiakini.com/rss/en/news.xml", "type": "news"},
    {"name": "Free Malaysia Today", "url": "https://www.freemalaysiatoday.com/category/nation/feed/", "type": "news"},
    {"name": "The Sun", "url": "https://thesun.my/rss", "type": "news"},
    {"name": "The Edge Malaysia", "url": "https://theedgemalaysia.com/rss.xml", "type": "news"},
    {"name": "Astro AWANI", "url": "https://www.astroawani.com/rss", "type": "news"},
    {"name": "The Borneo Post", "url": "https://www.theborneopost.com/feed/", "type": "news"},
    {"name": "The Jakarta Post", "url": "https://www.thejakartapost.com/rss", "type": "news"},
    {"name": "Kompas (Nasional)", "url": "https://rss.kompas.com/api/feed/nasional", "type": "news"},
    {"name": "Kompas (Internasional)", "url": "https://rss.kompas.com/api/feed/internasional", "type": "news"},
    {"name": "SINDOnews", "url": "https://rss.sindonews.com/feed/", "type": "news"},
    {"name": "CNBC Indonesia", "url": "https://www.cnbcindonesia.com/news/rss", "type": "news"},
    {"name": "Bangkok Post", "url": "https://www.bangkokpost.com/rss/data/topstories.xml", "type": "news"},
    {"name": "VnExpress International", "url": "https://vnexpress.net/rss/news.rss", "type": "news"},
    {"name": "Rappler", "url": "https://www.rappler.com/feed/", "type": "news"},
    {"name": "Philippine Daily Inquirer", "url": "https://www.inquirer.net/fullfeed/", "type": "news"},
]

STRONG_TERMS = [
    # MAF / ATM & units
    "maf", "atm", "angkatan tentera malaysia", "mindef", "kementerian pertahanan",
    "tdm", "tentera darat malaysia", "10 briged para", "10th parachute brigade",
    "ggk", "grup gerak khas", "ssg", "ramd", "rmr", "rr", "rar", "kad", "rac",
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
]

WEAK_TERMS = [
    "radar", "patrol", "maritime", "exercise", "drill", "deployment",
    "procurement", "contract", "base", "command", "security", "coast guard",
    "surveillance", "drone", "uav", "missile", "vessel", "fleet", "uas", "male uas",
]

SEA_GEO_TERMS = [
    "southeast asia", "asean", "malaysia", "indonesia", "singapore",
    "philippines", "thailand", "vietnam", "brunei", "myanmar", "cambodia",
    "laos", "timor-leste", "south china sea", "natuna", "spratly",
    "sabah", "sarawak", "johor", "penang", "labuan", "malacca", "sulawesi",
    "mindanao", "luzon", "malindo", "fpda",
]

NOISE_PENALTY_TERMS = [
    "super league", "sea games", "concert", "bts", "tourism", "palm oil",
    "halal", "haze", "remission", "box office", "crypto", "stock market",
    "traffic jam", "scam ring", "drug", "scandal", "guilty", "smuggling", "arrests", "smuggling", "manhunt"
]

AMBIGUOUS_ACRONYMS = {"ada", "rac", "pac", "lcs", "ssg", "rar", "mlrs", "mrls"}


def clean_text(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    txt = html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def normalize_title_key(title: str) -> str:
    # Strip trailing Google News publisher suffix like " - New Straits Times"
    base = re.sub(r"\s+-\s+[^-]{2,50}$", "", title.lower())
    return re.sub(r"[^a-z0-9]+", " ", base).strip()


def sanitize_xml(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    # Strip control characters that break XML parsers
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", text)
    # Escape bare '&' that are not valid XML entities
    text = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", text)
    return text


def parse_entries(xml_text: str, fallback_source: str) -> list[dict[str, str]]:
    root = ET.fromstring(xml_text)
    entries: list[dict[str, str]] = []

    # RSS 2.0 / RDF items
    for item in root.findall(".//item"):
        link_el = item.find("link")
        link = (link_el.text or "" if link_el is not None else "").strip()
        if not link and link_el is not None:
            link = (link_el.attrib.get("href") or "").strip()

        pub = (
            item.findtext("pubDate")
            or item.findtext("{http://purl.org/dc/elements/1.1/}date")
            or ""
        ).strip()

        source_el = item.find("source")
        publisher = (source_el.text or "").strip() if source_el is not None else ""

        entries.append({
            "title": (item.findtext("title") or "").strip(),
            "summary": (
                item.findtext("description")
                or item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
                or ""
            ).strip(),
            "link": link,
            "published": pub,
            "publisher": publisher or fallback_source,
        })

    # Atom entries
    atom_ns = "http://www.w3.org/2005/Atom"
    for entry in root.findall(f".//{{{atom_ns}}}entry"):
        link = ""
        for link_el in entry.findall(f"{{{atom_ns}}}link"):
            rel = (link_el.attrib.get("rel") or "alternate").lower()
            href = (link_el.attrib.get("href") or "").strip()
            if href and rel in ("alternate", ""):
                link = href
                break
            if href and not link:
                link = href

        pub = (
            entry.findtext(f"{{{atom_ns}}}updated")
            or entry.findtext(f"{{{atom_ns}}}published")
            or ""
        ).strip()

        entries.append({
            "title": (entry.findtext(f"{{{atom_ns}}}title") or "").strip(),
            "summary": (
                entry.findtext(f"{{{atom_ns}}}summary")
                or entry.findtext(f"{{{atom_ns}}}content")
                or ""
            ).strip(),
            "link": link,
            "published": pub,
            "publisher": fallback_source,
        })

    return entries


def fetch_entries(source: dict[str, Any], timeout: int = 20) -> list[dict[str, str]]:
    name = source["name"]
    url = source["url"]
    req = urllib.request.Request(url, headers=HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            ctype = (resp.headers.get("Content-Type") or "").lower()
    except Exception as exc:
        logging.warning("Source unavailable: %s (%s)", name, exc)
        return []

    head = raw[:400].lstrip().lower()
    looks_like_html = (
        head.startswith(b"<!doctype html")
        or head.startswith(b"<html")
        or ("text/html" in ctype and b"<rss" not in head and b"<feed" not in head and b"<rdf" not in head)
    )
    if looks_like_html:
        logging.warning("Skipped HTML/challenge response: %s", name)
        return []

    sanitized = sanitize_xml(raw)
    try:
        return parse_entries(sanitized, fallback_source=name)
    except ET.ParseError as exc:
        logging.warning("Feed XML parse error: %s (%s)", name, exc)
        return []


def score_article(title: str, summary: str, source_type: str) -> tuple[float, int, list[str]]:
    t_low = title.lower()
    s_low = summary.lower()
    combined = f"{t_low} {s_low}"

    has_sea = any(re.search(rf"\b{re.escape(g)}\b", combined) for g in SEA_GEO_TERMS)
    has_anchor = has_sea or source_type == "trusted_defense"

    score = 0.0
    strong_hits = 0
    matched: list[str] = []

    for term in STRONG_TERMS:
        if term in AMBIGUOUS_ACRONYMS and not has_anchor:
            continue
        pat = rf"\b{re.escape(term)}\b"
        if re.search(pat, t_low):
            score += 4.0
            strong_hits += 1
            matched.append(f"S:{term}")
        elif re.search(pat, s_low):
            score += 2.5
            strong_hits += 1
            matched.append(f"s:{term}")

    weak_score = 0.0
    for term in WEAK_TERMS:
        pat = rf"\b{re.escape(term)}\b"
        if re.search(pat, t_low):
            weak_score += 1.0
            matched.append(f"W:{term}")
        elif re.search(pat, s_low):
            weak_score += 0.5
            matched.append(f"w:{term}")
    score += min(weak_score, 2.0)

    if source_type != "trusted_defense" and strong_hits == 0:
        return 0.0, 0, matched

    for term in NOISE_PENALTY_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", combined):
            score -= 3.0
            matched.append(f"-N:{term}")

    return score, strong_hits, matched


def main() -> None:
    items: list[dict[str, Any]] = []
    seen_links: set[str] = set()
    seen_titles: set[str] = set()

    for source in SOURCES:
        name = source["name"]
        stype = source.get("type", "news")
        logging.info("Fetching %s (%s)", name, stype)

        try:
            entries = fetch_entries(source)
        except Exception as exc:
            logging.warning("Unexpected error on %s: %s", name, exc)
            continue

        kept = 0
        for entry in entries:
            title = clean_text(entry.get("title", ""))
            summary = clean_text(entry.get("summary", ""))
            link = (entry.get("link") or "").strip()
            title_key = normalize_title_key(title)

            if not title or not link or link in seen_links or (title_key and title_key in seen_titles):
                continue

            combined = f"{title} {summary}".lower()
            has_sea = any(re.search(rf"\b{re.escape(g)}\b", combined) for g in SEA_GEO_TERMS)
            score, strong_hits, matched = score_article(title, summary, stype)

            passed = (
                (has_sea and score >= 1.0)
                if stype == "trusted_defense"
                else (has_sea and score >= 4.0 and strong_hits >= 1)
            )
            if not passed:
                continue

            seen_links.add(link)
            if title_key:
                seen_titles.add(title_key)
            kept += 1
            items.append({
                "title": title,
                "summary": summary[:320],
                "link": link,
                "source": entry.get("publisher") or name,
                "feed": name,
                "published": entry.get("published") or "",
                "score": score,
                "matched": matched[:8],
            })

        logging.info("%s: %d military items kept", name, kept)

    items.sort(key=lambda x: x["score"], reverse=True)
    payload = {
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "count": len(items),
        "articles": items[:80],
    }

    out_path = Path("news.json")
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info("Wrote %d articles to %s", len(payload["articles"]), out_path)


if __name__ == "__main__":
    main()
