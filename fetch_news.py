import json
import logging
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path


# =====================================
# SOURCES (NEWS + SOCIAL RSS/ATOM)
# =====================================

SOURCES = [
    # --- Dedicated Defense & Indo-Pacific Feeds ---
    {
        "name": "The Diplomat (Security)",
        "type": "news",
        "category": "Indo-Pacific Security",
        "url": "https://thediplomat.com/category/security/feed/",
        "trusted_defense": True,
    },
    {
        "name": "Naval News",
        "type": "news",
        "category": "Naval & Maritime",
        "url": "https://www.navalnews.com/feed/",
        "trusted_defense": True,
    },
    {
        "name": "Defense News",
        "type": "news",
        "category": "Defense",
        "url": "https://www.defensenews.com/arc/outboundfeeds/rss/?outputType=xml",
        "trusted_defense": True,
    },
    {
        "name": "USNI News",
        "type": "news",
        "category": "Naval & Maritime",
        "url": "https://news.usni.org/feed",
        "trusted_defense": True,
    },
    {
        "name": "Breaking Defense",
        "type": "news",
        "category": "Defense",
        "url": "https://breakingdefense.com/feed/",
        "trusted_defense": True,
    },

    # --- Regional & Singapore ---
    {
        "name": "CNA Asia",
        "type": "news",
        "category": "Southeast Asia",
        "url": "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6511",
    },
    {
        "name": "The Straits Times",
        "type": "news",
        "category": "Regional News",
        "url": "https://www.straitstimes.com/asia/rss.xml",
    },

    # --- Malaysia (State Wire + Major Dailies/Portals) ---
    {
        "name": "BERNAMA",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.bernama.com/en/rssfeed.php",
    },
    {
        "name": "The Star",
        "type": "news",
        "category": "Malaysia and ASEAN",
        "url": "https://www.thestar.com.my/rss/News/Regional",
    },
    {
        "name": "New Straits Times",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.nst.com.my/news",
    },
    {
        "name": "Malay Mail",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.malaymail.com/",
    },
    {
        "name": "The Sun",
        "type": "news",
        "category": "Malaysia",
        "url": "https://thesun.my/",
    },
    {
        "name": "The Edge Malaysia",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.theedgemarkets.com/",
    },
    {
        "name": "The Borneo Post",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.theborneopost.com/",
    },
    {
        "name": "Malaysiakini",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.malaysiakini.com/",
    },
    {
        "name": "Free Malaysia Today",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.freemalaysiatoday.com/",
    },
    {
        "name": "Berita Harian",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.bharian.com.my/berita/nasional",
    },
    {
        "name": "Harian Metro",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.hmetro.com.my/",
    },
    {
        "name": "Sinar Harian",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.sinarharian.com.my/",
    },
    {
        "name": "Kosmo!",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.kosmo.com.my/",
    },
    {
        "name": "Astro AWANI",
        "type": "news",
        "category": "Malaysia",
        "url": "https://www.astroawani.com/",
    },

    # --- Indonesia (State Wire + Major Dailies/Portals) ---
    {
        "name": "ANTARA News (Latest)",
        "type": "news",
        "category": "Indonesia",
        "url": "https://en.antaranews.com/rss/latest-news.xml",
    },
    {
        "name": "ANTARA News (World)",
        "type": "news",
        "category": "Indonesia",
        "url": "https://en.antaranews.com/rss/world.xml",
    },
    {
        "name": "The Jakarta Post",
        "type": "news",
        "category": "Indonesia",
        "url": "https://www.thejakartapost.com/breaking/feed",
    },
    {
        "name": "Kompas (Nasional)",
        "type": "news",
        "category": "Indonesia",
        "url": "https://www.kompas.com/getrss/nasional",
    },
    {
        "name": "Kompas (Internasional)",
        "type": "news",
        "category": "Indonesia",
        "url": "https://www.kompas.com/getrss/internasional",
    },
    {
        "name": "GoKompas",
        "type": "news",
        "category": "Indonesia",
        "url": "https://go.kompas.com/",
    },
]
# Optional: inject extra RSS/JSON feeds in GitHub Actions secrets as JSON list
EXTRA_SOURCES_ENV = os.getenv("EXTRA_MILITARY_SOURCES_JSON", "").strip()

MAX_ARTICLES = 10
MIN_MILITARY_SCORE = 2
OUTPUT = Path(__file__).parent / "news.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s",
)


# =====================================
# MILITARY FILTER RULES (SEA-FOCUSED)
# =====================================

STRONG_MILITARY_TERMS = [
   # --- Top-Level Commands & Joint Forces ---
    "maf", "atm", "angkatan tentera malaysia", "markas angkatan tentera",
    "mk ab", "markas angkatan bersama", "joint forces command",
    "mindef malaysia", "kementerian pertahanan",

    # --- Army (TDM / Tentera Darat Malaysia) ---
    "tdm", "tentera darat malaysia", "malaysian army",
    "1st division", "2nd division", "3rd division", "4th division", "5th division",
    "10th parachute brigade", "10 briged para", "briged para", "pac", "rapid deployment force",
    "ggk", "grup gerak khas", "special service group", "ssg", "komando",
    "ramd", "rejimn askar melayu diraja", "rejimen askar melayu diraja",
    "rmr", "royal malay regiment",
    "rr", "rejimen renjer diraja", "royal ranger regiment", "rrr", "rar",
    "kad", "kor armor diraja", "royal armoured corps", "rac",
    "rad", "rejimen artileri diraja", "royal artillery regiment", "ada",
    "rsr", "rejimen semboyan diraja", "royal signals regiment",
    "rajd", "rejimen askar jurutera diraja", "royal engineers regiment",
    "kor polis tentera diraja", "kptd", "kor kesihatan diraja", "kor ordnans diraja",
    "kor perkhidmatan diraja", "putd", "pasukan udara tentera darat",
    "army aviation", "border regiment", "rejimen sempadan",
    "rejimen askar wataniah", "wataniah",

    # --- Army Hardware & Weapons Systems ---
    "pt-91m", "pendekar", "av8", "gempita", "adnan", "acv-300", "sibmas", "condor",
    "astros ii", "astros", "mlrs", "mrls", "multiple launch rocket",
    "g5 howitzer", "105mm lg1", "lg1", "nexter", "denel",
    "starstreak", "igla", "anza", "jernas", "rapier",
    "agusta a109", "a109 luh", "md530g", "black hawk",

    # --- Navy (TLDM / RMN) ---
    "tldm", "rmn", "tentera laut diraja malaysia", "royal malaysian navy",
    "paskal", "pasukan khas laut", "naval special forces",
    "mawill", "mawilla", "markas wilayah laut",
    "lumut naval base", "sepanggar naval base", "kota kinabalu naval base",
    "eastern fleet", "western fleet", "armada timur", "armada barat",
    "scorpene", "perdana menteri-class", "kd tunku abdul rahman", "kd tun razak",
    "maharaja lela", "lcs", "littoral combat ship", "lms", "littoral mission ship",
    "kedah-class", "lekiu-class", "kasturi-class", "laksamana-class",
    "mmea", "apmm", "maritime enforcement agency", "pengawal pantai",

    # --- Air Force (TUDM / RMAF) ---
    "tudm", "rmaf", "tentera udara diraja malaysia", "royal malaysian air force",
    "paskau", "pasukan khas udara", "air force special forces",
    "su-30mkm", "flanker", "f/a-18d", "hornet", "fa-50", "fa-50m",
    "hawk 208", "hawk 108", "a400m", "c-130h", "cn-235", "ec725", "h225m",
    "atr 72", "mpa", "maritime patrol aircraft", "anka", "uav",
    "gong kedak", "butterworth", "subang air base", "kuantan air base", "labuan air base",

    # --- Key Exercises & Bilateral Ops ---
    "eks keris strike", "keris strike", "eks malindo", "malindo",
    "bersama lima", "bersama shield", "fpda", "five power defence",
    "eks pahlawan", "eks satria perkasa", "eks parang terbang",
    "ops daulat", "esscom", "esszone", "lima langkawi",
]

MAF_RADAR_SURVEILLANCE_TERMS = [
    "gm400", "gm400a", "ground master 400", "tps-77", "an/tps-77",
    "anka-s", "tai anka", "scaneagle", "atr 72 mpa", "cn235 msa",
    "maritime domain awareness", "bintulu radar", "bukit jugra",
    "iads", "integrated area defence", "five power defence", "fpda",
]

WEAK_MILITARY_TERMS = [
    "troops", "soldiers", "fleet", "vessel", "warship", "base", "sanctions",
    "weapons", "arms deal", "procurement", "radar", "sovereignty", "standoff",
    "incursion", "border clash", "maritime",
]

# Reduces false positives from business, sports, weather, or tech stories
NOISE_PENALTY_TERMS = [
    "box office", "movie", "film", "premier league", "football", "transfer",
    "stock market", "ipo", "crypto", "recipe", "weather forecast", "typhoon relief",
    "strike action", "union strike", "layoffs",
]


def score_military_relevance(title: str, summary: str, source_type: str) -> tuple[int, list[str]]:
    text = f"{title} {summary}".lower()
    score = 0
    matched = []

    for term in STRONG_MILITARY_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", text):
            score += 3 if term in title.lower() else 2
            matched.append(term)

    for term in WEAK_MILITARY_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", text):
            score += 1
            matched.append(term)

    for term in NOISE_PENALTY_TERMS:
        if term in text:
            score -= 3

    # Social accounts curated for defense can get a slight boost if not obviously off-topic
    if source_type == "social" and score > 0:
        score += 1

    return score, matched[:8]


# =====================================
# CLEAN ARTICLE TEXT
# =====================================

class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def clean_text(value: str) -> str:
    if not value:
        return ""
    parser = TextParser()
    parser.feed(unescape(value))
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


# =====================================
# PARSE PUBLICATION DATE
# =====================================

def parse_date(value: str) -> str:
    if not value:
        return ""
    try:
        # Handles RFC 2822 and ISO-8601 strings
        if value.endswith("Z") or "T" in value:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        else:
            dt = parsedate_to_datetime(value)

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        return ""


def sort_key_date(iso_str: str) -> float:
    if not iso_str:
        return float("-inf")
    try:
        return datetime.fromisoformat(iso_str).timestamp()
    except ValueError:
        return float("-inf")


# =====================================
# XML HELPERS
# =====================================

def child_text(element, names):
    for child in element:
        tag = child.tag.split("}")[-1].lower()
        if tag in names:
            # Prefer CDATA / nested text if present
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def article_link(element):
    for child in element:
        tag = child.tag.split("}")[-1].lower()
        if tag == "link":
            if child.attrib.get("href"):
                return child.attrib["href"].strip()
            if child.text and child.text.strip():
                return child.text.strip()
    return ""


# =====================================
# FETCH ONE RSS/ATOM FEED
# =====================================

def fetch_feed(source: dict) -> list[dict]:
    logging.info("Fetching %s (%s)", source["name"], source.get("type", "news"))

    request = urllib.request.Request(
        source["url"],
        headers={
            "User-Agent": "SEADefenseBrief/1.1 (+https://github.com)",
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
        },
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        content = response.read()

    root = ET.fromstring(content)
    items = []

    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag not in ("item", "entry"):
            continue

        raw_title = child_text(elem, ["title"])
        raw_desc = child_text(elem, ["description", "summary", "encoded", "content"])
        published_raw = child_text(elem, ["pubdate", "published", "updated", "date"])
        link = article_link(elem)

        title = clean_text(raw_title)
        summary = clean_text(raw_desc)

        # Social posts often omit <title> and put everything in description
        if not title and summary:
            title = summary[:110] + ("..." if len(summary) > 110 else "")

        if not link or not link.startswith(("https://", "http://")):
            continue

        source_type = source.get("type", "news")
        score, matched_terms = score_military_relevance(title, summary, source_type)

        if score < MIN_MILITARY_SCORE:
            continue

        items.append({
            "title": title,
            "summary": summary[:500],
            "link": link,
            "source": source["name"],
            "source_type": source_type,
            "category": source.get("category", "Defense"),
            "military_score": score,
            "matched_terms": matched_terms,
            "published": parse_date(published_raw),
        })

    logging.info("%s: %d military items kept", source["name"], len(items))
    return items


# =====================================
# MAIN
# =====================================

def load_sources() -> list[dict]:
    sources = list(SOURCES)
    if EXTRA_SOURCES_ENV:
        try:
            extra = json.loads(EXTRA_SOURCES_ENV)
            if isinstance(extra, list):
                sources.extend(extra)
        except json.JSONDecodeError as err:
            logging.warning("Invalid EXTRA_MILITARY_SOURCES_JSON: %s", err)
    return sources


def main():
    sources = load_sources()
    collected = []

    for source in sources:
        try:
            collected.extend(fetch_feed(source))
        except Exception as error:
            logging.warning("Source unavailable: %s (%s)", source["name"], error)

    # Deduplicate by URL and normalized title
    unique = []
    seen_links = set()
    seen_titles = set()

    for item in collected:
        norm_title = re.sub(r"\W+", "", item["title"].lower())[:80]
        if item["link"] in seen_links or (norm_title and norm_title in seen_titles):
            continue
        seen_links.add(item["link"])
        if norm_title:
            seen_titles.add(norm_title)
        unique.append(item)

    # Rank by recency first, with military_score as tie-breaker
    unique.sort(
        key=lambda x: (sort_key_date(x["published"]), x["military_score"]),
        reverse=True,
    )

    if not unique:
        raise RuntimeError(
            "No military items matched. Existing news.json preserved."
        )

    latest = unique[:MAX_ARTICLES]

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_articles": len(latest),
        "filter": {
            "min_score": MIN_MILITARY_SCORE,
            "focus": "Southeast Asia military & defense",
        },
        "articles": latest,
    }

    OUTPUT.write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    logging.info("Saved %d military items to %s", len(latest), OUTPUT)


if __name__ == "__main__":
    main()
