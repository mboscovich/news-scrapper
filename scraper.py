#!/usr/bin/env python3
"""
News scraper that generates RSS feeds from configured news sites.
"""

import os
import re
import sys
import hashlib
import logging
from datetime import datetime, timezone
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from xml.etree.ElementTree import Element, SubElement, tostring
from xml.dom import minidom

import requests
from bs4 import BeautifulSoup

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

BASE_URL = "https://www.lapoliticaonline.com"
ENCODING = "iso-8859-1"
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", Path(__file__).parent / "feeds"))


@dataclass
class Article:
    title: str
    url: str
    date: Optional[str] = None
    image_url: Optional[str] = None
    summary: Optional[str] = None

    @property
    def guid(self) -> str:
        return hashlib.md5(self.url.encode()).hexdigest()

    @property
    def pub_date(self) -> Optional[str]:
        if not self.date:
            return None
        try:
            # Input format: DD/MM/YYYY
            dt = datetime.strptime(self.date, "%d/%m/%Y").replace(tzinfo=timezone.utc)
            return dt.strftime("%a, %d %b %Y %H:%M:%S %z")
        except ValueError:
            return None


def fetch_html(url: str) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
    }
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    return resp.content.decode(ENCODING, errors="replace")


def parse_articles(html: str) -> list[Article]:
    """Extract articles from LaPoliticaOnline homepage HTML."""
    soup = BeautifulSoup(html, "html.parser")
    articles: list[Article] = []
    seen_urls: set[str] = set()

    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"].strip()

        # Only internal article links (section/slug pattern, at least 2 segments)
        if not re.match(r"^/[a-z][a-z0-9-]*/[a-z0-9-]+/?$", href):
            continue

        # Skip navigation/section links without enough path depth
        parts = [p for p in href.split("/") if p]
        if len(parts) < 2:
            continue

        title = a_tag.get_text(strip=True)
        if len(title) < 15:
            continue

        url = BASE_URL + href
        if url in seen_urls:
            continue
        seen_urls.add(url)

        # Walk up to find the containing item block
        container = a_tag.parent
        for _ in range(5):
            if container is None:
                break
            if container.get("class") and any(
                "item" in c for c in container.get("class", [])
            ):
                break
            container = container.parent

        date = None
        image_url = None
        summary = None

        if container:
            # Date: look for DD/MM/YYYY pattern in the block
            text = container.get_text(" ", strip=True)
            date_match = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", text)
            if date_match:
                date = date_match.group(1)

            # Image: prefer srcset with /files/ path (not base64)
            for img_tag in container.find_all(["img", "source"]):
                for attr in ("srcset", "src", "data-src"):
                    val = img_tag.get(attr, "")
                    # Take first URL from srcset if multiple
                    val = val.split(",")[0].split(" ")[0].strip()
                    if val.startswith("/files/"):
                        image_url = BASE_URL + val
                        break
                if image_url:
                    break

            # Summary: look for a <p> or summary div
            p = container.find("p")
            if p:
                summary = p.get_text(strip=True)

        articles.append(
            Article(title=title, url=url, date=date, image_url=image_url, summary=summary)
        )

    return articles


def build_rss(articles: list[Article], site_title: str, site_url: str, site_desc: str) -> str:
    rss = Element("rss", version="2.0")
    rss.set("xmlns:media", "http://search.yahoo.com/mrss/")
    rss.set("xmlns:atom", "http://www.w3.org/2005/Atom")

    channel = SubElement(rss, "channel")
    SubElement(channel, "title").text = site_title
    SubElement(channel, "link").text = site_url
    SubElement(channel, "description").text = site_desc
    SubElement(channel, "language").text = "es-ar"
    SubElement(channel, "lastBuildDate").text = datetime.now(timezone.utc).strftime(
        "%a, %d %b %Y %H:%M:%S %z"
    )
    atom_link = SubElement(channel, "atom:link")
    atom_link.set("href", site_url)
    atom_link.set("rel", "self")
    atom_link.set("type", "application/rss+xml")

    for art in articles:
        item = SubElement(channel, "item")
        SubElement(item, "title").text = art.title
        SubElement(item, "link").text = art.url
        SubElement(item, "guid", isPermaLink="true").text = art.url
        if art.pub_date:
            SubElement(item, "pubDate").text = art.pub_date
        if art.summary:
            SubElement(item, "description").text = art.summary
        if art.image_url:
            media = SubElement(item, "media:content")
            media.set("url", art.image_url)
            media.set("medium", "image")

    raw = tostring(rss, encoding="unicode")
    return minidom.parseString(raw).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


def scrape_lapoliticaonline() -> list[Article]:
    log.info("Fetching La Política Online...")
    html = fetch_html(BASE_URL)
    articles = parse_articles(html)
    log.info("Found %d articles", len(articles))
    return articles


def main() -> None:
    OUTPUT_DIR.mkdir(exist_ok=True)

    articles = scrape_lapoliticaonline()

    rss_content = build_rss(
        articles=articles,
        site_title="La Política Online",
        site_url=BASE_URL,
        site_desc="Noticias de política argentina — La Política Online",
    )

    output_file = OUTPUT_DIR / "lapoliticaonline.xml"
    output_file.write_text(rss_content, encoding="utf-8")
    log.info("RSS written to %s (%d items)", output_file, len(articles))

    # Preview
    for art in articles[:5]:
        print(f"  [{art.date}] {art.title[:70]}")
        print(f"           {art.url}")


if __name__ == "__main__":
    main()
