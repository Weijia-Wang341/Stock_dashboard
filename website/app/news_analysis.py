"""Source filtering and cautious, headline-based catalyst context."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

from . import config

SOURCE_DOMAINS = {
    "Reuters": ("reuters.com",),
    "Associated Press": ("apnews.com",),
    "CNBC": ("cnbc.com",),
    "MarketWatch": ("marketwatch.com",),
    "The Wall Street Journal": ("wsj.com",),
    "Barrons": ("barrons.com",),
    "Bloomberg": ("bloomberg.com",),
    "Financial Times": ("ft.com",),
    "Investor's Business Daily": ("investors.com",),
    "Morningstar": ("morningstar.com",),
    "PR Newswire": ("prnewswire.com",),
    "Business Wire": ("businesswire.com",),
}
SOURCE_ALIASES = {"Barron's": "Barrons", "WSJ": "The Wall Street Journal", "AP": "Associated Press"}

TOPICS = [
    (r"\b(earnings|guidance|revenue|eps|profit|margins?)\b", "Earnings / outlook",
     "Check the reported figures, consensus comparison and forward guidance; a headline alone cannot establish a beat or miss."),
    (r"\b(upgrade|downgrade|price target|analyst)\b", "Analyst action",
     "Check the target change and underlying estimates; an analyst opinion is not a change in company results."),
    (r"\b(acquisition|merger|buyout|partnership|contract)\b", "Deal / contract",
     "Check deal size, closing conditions and expected revenue contribution; an announcement may not translate into near-term profit."),
    (r"\b(fed|federal reserve|inflation|cpi|interest rates?|payrolls)\b", "Macro / rates",
     "Compare the stock with SPY and its sector; a broad market move can dominate company-specific news."),
    (r"\b(lawsuit|antitrust|regulator|regulatory|export controls?|tariffs?)\b", "Policy / legal",
     "Check whether this is a proposal or a final decision and which revenue streams are exposed."),
    (r"\b(ai|artificial intelligence|chips?|semiconductor|cloud)\b", "AI / technology",
     "Look for measurable orders, revenue and margins; thematic exposure alone does not establish earnings growth."),
]


def normalize_news(items: list[dict[str, Any]], symbol: str, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=config.NEWS_LOOKBACK_HOURS)
    results = []
    seen = set()
    for item in items:
        publisher = item.get("publisher", "")
        if isinstance(publisher, dict):
            publisher = publisher.get("name", "")
        publisher = SOURCE_ALIASES.get(publisher, publisher)
        if publisher not in config.TRUSTED_NEWS_SOURCES:
            continue
        url = item.get("article_url") or item.get("url") or item.get("link") or ""
        try:
            parsed = urlsplit(url)
        except ValueError:
            continue
        domains = SOURCE_DOMAINS.get(publisher, ()) + ("finance.yahoo.com",)
        if parsed.scheme != "https" or not any(parsed.hostname == d or (parsed.hostname or "").endswith("." + d) for d in domains):
            continue
        tickers = item.get("tickers") or item.get("relatedTickers") or []
        if symbol.upper() not in [str(t).upper() for t in tickers]:
            continue
        published = item.get("published_utc") or item.get("providerPublishTime")
        try:
            stamp = datetime.fromtimestamp(published, timezone.utc) if isinstance(published, (int, float)) else datetime.fromisoformat(str(published).replace("Z", "+00:00"))
        except (ValueError, TypeError, OverflowError, OSError):
            continue
        if stamp.tzinfo is None or not cutoff <= stamp <= now:
            continue
        title = str(item.get("title") or "").strip()
        if not title or url in seen or title.casefold() in seen:
            continue
        seen.update((url, title.casefold()))
        results.append({
            "title": title, "description": str(item.get("description") or ""),
            "url": url, "publisher": publisher, "published_utc": stamp.isoformat(),
            "tickers": tickers, "insights": item.get("insights") or [],
            "source_type": "Company press release" if publisher in {"PR Newswire", "Business Wire"} else "News reporting",
        })
    return sorted(results, key=lambda item: item["published_utc"], reverse=True)[:5]


def analyze_catalysts(news: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    for item in news:
        text = f"{item.get('title', '')} {item.get('description', '')}"
        match = next(((topic, question) for pattern, topic, question in TOPICS if re.search(pattern, text, re.IGNORECASE)), None)
        topic, question = match or ("Company update", "Read the source and verify what changed in the business before linking this headline to the stock move.")
        results.append({**item, "topic": topic, "review": question, "evidence": "Possible catalyst; price-move cause unconfirmed"})
    return results
