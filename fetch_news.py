
import json
import logging
import re
import urllib.request
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path


# =====================================
# NEWS SOURCES
# =====================================

FEEDS = [
    {
        "name": "CNA Asia",
        "category": "Southeast Asia",
        "url": "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6511"
    },
    {
        "name": "The Straits Times",
        "category": "Regional News",
        "url": "https://www.straitstimes.com/asia/rss.xml"
    },
    {
        "name": "The Star",
        "category": "Malaysia and ASEAN",
        "url": "https://www.thestar.com.my/rss/News/Regional"
    },
    {
        "name": "The Jakarta Post",
        "category": "Indonesia",
        "url": "https://www.thejakartapost.com/breaking/feed"
    }
]

MAX_ARTICLES = 5
OUTPUT = Path(__file__).parent / "news.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s"
)


# =====================================
# CLEAN ARTICLE TEXT
# =====================================

class TextParser(HTMLParser):

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def clean_text(value):

    if not value:
        return ""

    parser = TextParser()
    parser.feed(unescape(value))

    return re.sub(
        r"\s+",
        " ",
        " ".join(parser.parts)
    ).strip()


# =====================================
# PARSE PUBLICATION DATE
# =====================================

def parse_date(value):

    if not value:
        return ""

    try:
        result = parsedate_to_datetime(value)

        if result.tzinfo is None:
            result = result.replace(
                tzinfo=timezone.utc
            )

        return result.astimezone(
            timezone.utc
        ).isoformat()

    except (ValueError, TypeError, OverflowError):
        return ""


# =====================================
# XML HELPERS
# =====================================

def child_text(element, names):

    for child in element:

        tag = child.tag.split("}")[-1].lower()

        if tag in names:
            return child.text or ""

    return ""


def article_link(element):

    for child in element:

        tag = child.tag.split("}")[-1].lower()

        if tag == "link":

            if child.attrib.get("href"):
                return child.attrib["href"]

            if child.text:
                return child.text.strip()

    return ""


# =====================================
# FETCH ONE RSS FEED
# =====================================

def fetch_feed(feed):

    logging.info("Fetching %s", feed["name"])

    request = urllib.request.Request(
        feed["url"],
        headers={
            "User-Agent": "DailyBrief/1.0",
            "Accept": "application/rss+xml, application/xml"
        }
    )

    with urllib.request.urlopen(
        request,
        timeout=25
    ) as response:

        content = response.read()

    root = ET.fromstring(content)

    articles = []

    for item in root.iter():

        tag = item.tag.split("}")[-1].lower()

        if tag not in ("item", "entry"):
            continue

        title = child_text(item, ["title"])

        description = child_text(
            item,
            ["description", "summary", "encoded", "content"]
        )

        published = child_text(
            item,
            ["pubdate", "published", "updated", "date"]
        )

        link = article_link(item)

        title = clean_text(title)
        summary = clean_text(description)

        if not title or not link:
            continue

        # Only accept HTTP/HTTPS links.
        if not link.startswith(("https://", "http://")):
            continue

        articles.append({
            "title": title,
            "summary": summary[:500],
            "link": link,
            "source": feed["name"],
            "category": feed["category"],
            "published": parse_date(published)
        })

    logging.info(
        "%s: %d articles",
        feed["name"],
        len(articles)
    )

    return articles


# =====================================
# MAIN
# =====================================

def main():

    articles = []

    for feed in FEEDS:

        try:
            articles.extend(fetch_feed(feed))

        except Exception as error:

            logging.warning(
                "Feed unavailable: %s (%s)",
                feed["name"],
                error
            )

    # Remove duplicate URLs.
    unique = []
    seen = set()

    for article in articles:

        if article["link"] in seen:
            continue

        seen.add(article["link"])
        unique.append(article)

    # Sort newest first.
    unique.sort(
        key=lambda x: x["published"],
        reverse=True
    )

    if not unique:
        raise RuntimeError(
            "No news retrieved. Existing news.json preserved."
        )

    latest = unique[:MAX_ARTICLES]

    result = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "total_articles": len(latest),

        "articles": latest
    }

    OUTPUT.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    logging.info(
        "Saved %d articles",
        len(latest)
    )


if __name__ == "__main__":
    main()
