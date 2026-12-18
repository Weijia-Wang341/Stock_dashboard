"""One report model shared by the website and the unattended email job."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import config, storage
from .cache import ttl_cache
from .reports import format_number, format_pct
from .scan import build_watchlist_scan

NEW_YORK = ZoneInfo("America/New_York")


def last_completed_session(now: datetime) -> str:
    calendar = xcals.get_calendar("XNYS")
    today = pd.Timestamp(now.astimezone(NEW_YORK).date())
    session = calendar.date_to_session(today, direction="previous")
    if calendar.session_close(session) > pd.Timestamp(now):
        session = calendar.previous_session(session)
    return session.strftime("%Y-%m-%d")


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def build_daily_brief(now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    watchlist = storage.watchlist_symbols()
    holdings = storage.holdings_symbols()
    symbols = list(dict.fromkeys(watchlist + holdings + ["SPY", "QQQ"]))
    rows = build_watchlist_scan(symbols, include_fundamentals=True, include_news=True)
    expected = last_completed_session(now)
    today = now.astimezone(NEW_YORK).date().isoformat()
    by_symbol = {row["symbol"]: row for row in rows}
    missing = [symbol for symbol in symbols if symbol not in by_symbol]
    warnings = []
    if missing:
        warnings.append("Price data unavailable: " + ", ".join(missing))
    for row in rows:
        as_of = row.get("price_as_of")
        is_crypto = row["symbol"] in {"BTC", "BTC-USD"}
        row_expected = (now.astimezone(timezone.utc).date() - timedelta(days=1)).isoformat() if is_crypto else expected
        row["data_ok"] = bool(as_of and row_expected <= as_of <= today)
        row["data_status"] = "Available daily bar" if row["data_ok"] else "Stale or undated price"
        if not row["data_ok"]:
            warnings.append(f"{row['symbol']}: price date {as_of or 'unknown'}; expected {row_expected} or later.")
        earnings = row.get("earnings_date")
        row["earnings_warning"] = "Next earnings date unavailable; verify before entry."
        if earnings:
            try:
                days = (datetime.fromisoformat(earnings).date() - now.astimezone(NEW_YORK).date()).days
                row["earnings_warning"] = f"Next earnings: {earnings}." if days >= 0 else "Provider earnings date is past; verify the next report date."
                if 0 <= days <= 7:
                    row["earnings_warning"] = f"Earnings within {days} day(s): {earnings}. Gap risk may invalidate planned levels."
            except ValueError:
                pass
    watch_rows = [row for row in rows if row["symbol"] in watchlist]
    top = [row for row in watch_rows if row["data_ok"] and row.get("setup") in {"A-watch", "B-watch"}
           and row.get("swing_plan", {}).get("entry") is not None][:5]
    moves = sorted(
        [row for row in rows if row["symbol"] in set(watchlist + holdings) and row["data_ok"] and row.get("change_pct") is not None and abs(row["change_pct"]) >= 3],
        key=lambda row: abs(row["change_pct"]), reverse=True,
    )[:8]
    latest_news = {}
    for row in rows:
        for item in row.get("catalysts", []):
            latest_news.setdefault(item["url"], {**item, "symbol": row["symbol"]})
    return _clean({
        "generated_at": now.isoformat(), "generated_ny": now.astimezone(NEW_YORK).strftime("%Y-%m-%d %I:%M %p %Z"),
        "expected_session": expected, "status": "Data check needed" if warnings else "Report ready",
        "warnings": warnings, "missing": missing, "requested_count": len(symbols),
        "available_count": len(rows), "top": top, "movers": moves,
        "fundamentals_count": sum(bool(row.get("fundamentals_available")) for row in rows),
        "news_count": len(latest_news),
        "latest_news": sorted(latest_news.values(), key=lambda item: item["published_utc"], reverse=True)[:8],
        "holdings": [by_symbol.get(s, {"symbol": s, "company_name": s, "data_ok": False, "data_status": "No price data", "position_rating": {"rating": "Unavailable", "reasons": []}, "catalysts": []}) for s in holdings],
        "market": [by_symbol[s] for s in ["SPY", "QQQ"] if s in by_symbol],
        "items": watch_rows,
    })


@ttl_cache(config.NEWS_TTL_SECONDS)
def get_daily_brief() -> dict[str, Any]:
    return build_daily_brief()


def render_daily_brief(report: dict[str, Any]) -> str:
    env = Environment(loader=FileSystemLoader(config.WEBSITE_ROOT / "templates"), autoescape=select_autoescape(["html"]))
    env.filters.update(pct=format_pct, num=format_number)
    return env.get_template("daily_email.html").render(report=report)


def write_daily_brief(report: dict[str, Any], output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    html_path, json_path = output_dir / "daily-report.html", output_dir / "daily-report.json"
    html_path.write_text(render_daily_brief(report), encoding="utf-8")
    json_path.write_text(json.dumps(_clean(report), indent=2, allow_nan=False), encoding="utf-8")
    return html_path, json_path
