from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import config, storage
from .cache import clear_all_caches
from .data_sources import fetch_fundamentals, fetch_news, get_market_context, get_price_snapshot
from .notes_engine import build_analysis_summary
from .paper_trading import get_portfolio_summary, load_equity_curve, load_trades, reset_portfolio, run_daily_cycle
from .position_rating import rate_position
from .reports import format_number, format_pct
from .scan import build_fundamental_rows, build_performance_rows, build_watchlist_scan
from .scoring import rank_sectors, score_swing_candidate
from .strategy import suggest_strategies
from .daily_brief import get_daily_brief, render_daily_brief

app = FastAPI(title="Swing Trade Dashboard")
app.mount("/static", StaticFiles(directory=str(config.WEBSITE_ROOT / "static")), name="static")
templates = Jinja2Templates(directory=str(config.WEBSITE_ROOT / "templates"))


def _is_nan(value: Any) -> bool:
    return value is None or (isinstance(value, float) and value != value)


def _fmt_currency(value: Any) -> str:
    if _is_nan(value):
        return "n/a"
    try:
        return f"${float(value):,.0f}"
    except Exception:
        return "n/a"


def _fmt_price(value: Any) -> str:
    if _is_nan(value):
        return "n/a"
    try:
        return f"${float(value):,.2f}"
    except Exception:
        return "n/a"


templates.env.filters["pct"] = format_pct
templates.env.filters["num"] = format_number
templates.env.filters["currency"] = _fmt_currency
templates.env.filters["price"] = _fmt_price
templates.env.filters["isnan"] = _is_nan

_LAST_REFRESH: dict[str, str] = {"at": ""}


def _touch_refresh() -> str:
    _LAST_REFRESH["at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return _LAST_REFRESH["at"]


def base_context(request: Request, active: str) -> dict[str, Any]:
    symbols = storage.watchlist_symbols()
    return {
        "request": request,
        "active": active,
        "last_refresh": _LAST_REFRESH["at"] or "not yet loaded",
        "watchlist_count": len(symbols),
        "watchlist_default_symbol": symbols[0] if symbols else "AAPL",
    }


@app.get("/", response_class=HTMLResponse)
def candidates_page(request: Request, sort: str = "score", include_fundamentals: bool = False, include_news: bool = False):
    watchlist = storage.watchlist_symbols()
    scan_rows = build_watchlist_scan(watchlist, include_fundamentals=include_fundamentals, include_news=include_news)
    if not _LAST_REFRESH["at"]:
        _touch_refresh()
    context = base_context(request, "candidates")
    all_row_tags = sorted({tag for row in scan_rows for tag in row.get("tags", [])})
    context.update(
        {
            "scan_rows": scan_rows,
            "market_context": get_market_context(),
            "include_fundamentals": include_fundamentals,
            "include_news": include_news,
            "all_row_tags": all_row_tags,
        }
    )
    return templates.TemplateResponse(request, "candidates.html", context)


@app.get("/daily-report", response_class=HTMLResponse)
def daily_report_page(request: Request):
    context = base_context(request, "daily-report")
    context["report"] = get_daily_brief()
    return templates.TemplateResponse(request, "daily_report.html", context)


@app.get("/daily-report/download", response_class=HTMLResponse)
def download_daily_report():
    return HTMLResponse(render_daily_brief(get_daily_brief()), headers={"Content-Disposition": 'attachment; filename="daily-report.html"'})


@app.post("/daily-report/refresh")
def refresh_daily_report():
    clear_all_caches()
    return RedirectResponse("/daily-report", status_code=303)


@app.post("/api/scan/refresh")
def refresh_scan():
    clear_all_caches()
    return JSONResponse({"ok": True, "refreshed_at": _touch_refresh()})


@app.post("/api/scan/save")
def save_scan(include_fundamentals: bool = False, include_news: bool = False):
    watchlist = storage.watchlist_symbols()
    scan_rows = build_watchlist_scan(watchlist, include_fundamentals=include_fundamentals, include_news=include_news)
    path = storage.save_scan_history(scan_rows, label="watchlist")
    return JSONResponse({"ok": True, "saved_as": path.name})


@app.get("/market-pulse", response_class=HTMLResponse)
def market_pulse_page(request: Request):
    watchlist_items = storage.load_watchlist()
    watchlist = [item["symbol"] for item in watchlist_items]
    scan_rows = build_watchlist_scan(watchlist, include_fundamentals=True, include_news=True)
    top_picks = [row for row in scan_rows if row["setup"] in ("A-watch", "B-watch")][:8]

    sectors = rank_sectors()
    leading_sectors = {row["sector"] for row in sectors[:3]}
    aligned_symbols = [row for row in scan_rows if row.get("sector") in leading_sectors]

    context = base_context(request, "market-pulse")
    context.update(
        {
            "market_context": get_market_context(),
            "sectors": sectors,
            "top_picks": top_picks,
            "aligned_symbols": aligned_symbols[:10],
        }
    )
    return templates.TemplateResponse(request, "market_pulse.html", context)


@app.get("/markets", response_class=HTMLResponse)
def markets_page(request: Request):
    panels = []
    for symbol in config.MARKETS_PAGE_SYMBOLS:
        snap = get_price_snapshot(symbol)
        panels.append({"symbol": symbol, "snap": snap, "chart_data": _chart_data_from_snap(snap)})

    context = base_context(request, "markets")
    context.update({"panels": panels})
    return templates.TemplateResponse(request, "markets.html", context)


@app.get("/holdings", response_class=HTMLResponse)
def holdings_page(request: Request, symbol: str | None = None):
    holding_items = storage.load_holdings()
    holdings = [item["symbol"] for item in holding_items]
    if not holdings:
        context = base_context(request, "holdings")
        context.update({"holdings": [], "performance": [], "fundamentals": [], "selected": None})
        return templates.TemplateResponse(request, "holdings.html", context)

    selected = (symbol or holdings[0]).strip().upper()
    if selected not in holdings:
        selected = holdings[0]

    performance = build_performance_rows(holdings)
    snap = get_price_snapshot(selected)
    fund = fetch_fundamentals(selected)
    news = fetch_news(selected)
    score, reasons, setup = score_swing_candidate(snap, fund, news)
    fundamentals = [
        {
            "symbol": selected,
            "setup": setup,
            "score": score,
            "sector": fund.get("sector"),
            "industry": fund.get("industry"),
            "market_cap": fund.get("market_cap"),
            "trailing_pe": fund.get("pe"),
            "beta": fund.get("beta"),
            "earnings_date": fund.get("earnings_date") or "n/a",
            "news_count": len(news),
            "technical_read": "; ".join(reasons[:3]) if reasons else "No strong technical signal",
        }
    ]
    notes = storage.get_notes(selected)
    analysis = build_analysis_summary(selected, snap, fund, notes, news, score, setup, reasons)
    strategies = suggest_strategies(snap, fund)
    position_rating = rate_position(snap, fund)
    tags = storage.get_tags_for_symbol(selected)

    context = base_context(request, "holdings")
    context.update(
        {
            "holdings": holdings,
            "performance": performance,
            "fundamentals": fundamentals,
            "selected": selected,
            "snap": snap,
            "fund": fund,
            "news": news,
            "score": score,
            "setup": setup,
            "reasons": reasons,
            "notes": notes,
            "analysis": analysis,
            "strategies": strategies,
            "position_rating": position_rating,
            "tags": tags,
        }
    )
    return templates.TemplateResponse(request, "holdings.html", context)


@app.post("/api/notes/{symbol}")
def save_notes_endpoint(symbol: str, thesis: str = Form(""), earnings_notes: str = Form(""), news_notes: str = Form("")):
    saved = storage.save_notes(symbol, thesis=thesis, earnings_notes=earnings_notes, news_notes=news_notes)
    return JSONResponse({"ok": True, "notes": saved})


def _chart_data_from_snap(snap: dict[str, Any] | None, bars: int = 180) -> dict[str, Any] | None:
    history = snap.get("history") if snap else None
    if history is None or history.empty:
        return None
    tail = history.tail(bars)
    return {
        "dates": [d.strftime("%Y-%m-%d") for d in tail.index],
        "open": tail["open"].round(2).tolist(),
        "high": tail["high"].round(2).tolist(),
        "low": tail["low"].round(2).tolist(),
        "close": tail["close"].round(2).tolist(),
        "volume": tail["volume"].tolist(),
        "ema20": tail["close"].ewm(span=20, adjust=False).mean().round(2).tolist(),
        "sma50": tail["close"].rolling(50).mean().round(2).tolist(),
        "sma200": tail["close"].rolling(200).mean().round(2).tolist(),
    }


@app.get("/deep-dive/{symbol}", response_class=HTMLResponse)
def deep_dive_page(request: Request, symbol: str):
    symbol = symbol.strip().upper()
    snap = get_price_snapshot(symbol)
    fund = fetch_fundamentals(symbol)
    news = fetch_news(symbol)
    score, reasons, setup = score_swing_candidate(snap, fund, news) if snap else (0, [], "n/a")
    notes = storage.get_notes(symbol)
    strategies = suggest_strategies(snap, fund) if snap else []
    tags = storage.get_tags_for_symbol(symbol)
    chart_data = _chart_data_from_snap(snap)

    context = base_context(request, "deep-dive")
    context.update(
        {
            "symbol": symbol,
            "watchlist": storage.watchlist_symbols(),
            "snap": snap,
            "fund": fund,
            "news": news,
            "score": score,
            "setup": setup,
            "reasons": reasons,
            "notes": notes,
            "chart_data": chart_data,
            "strategies": strategies,
            "tags": tags,
        }
    )
    return templates.TemplateResponse(request, "deep_dive.html", context)


@app.get("/watchlist", response_class=HTMLResponse)
def watchlist_manager_page(request: Request):
    context = base_context(request, "watchlist")
    context.update(
        {
            "watchlist": storage.load_watchlist(),
            "holdings": storage.load_holdings(),
            "suggested_tags": config.SUGGESTED_TAGS,
            "all_tags": storage.all_known_tags(),
        }
    )
    return templates.TemplateResponse(request, "watchlist_manager.html", context)


@app.post("/api/watchlist/add")
def add_watchlist(symbol: str = Form(...), notes: str = Form(""), tags: str = Form("")):
    snap = get_price_snapshot(symbol)
    if not snap:
        return JSONResponse({"ok": False, "error": f"'{symbol.upper()}' did not resolve to any price data."}, status_code=400)
    items = storage.add_watchlist_symbol(symbol, notes, tags)
    return JSONResponse({"ok": True, "watchlist": items})


@app.post("/api/watchlist/remove")
def remove_watchlist(symbol: str = Form(...)):
    items = storage.remove_watchlist_symbol(symbol)
    return JSONResponse({"ok": True, "watchlist": items})


@app.post("/api/watchlist/tags")
def tag_watchlist(symbol: str = Form(...), tags: str = Form("")):
    items = storage.update_watchlist_tags(symbol, tags)
    return JSONResponse({"ok": True, "watchlist": items})


@app.post("/api/holdings/tags")
def tag_holding(symbol: str = Form(...), tags: str = Form("")):
    items = storage.update_holding_tags(symbol, tags)
    return JSONResponse({"ok": True, "holdings": items})


@app.post("/api/holdings/add")
def add_holding(symbol: str = Form(...), notes: str = Form(""), tags: str = Form("")):
    snap = get_price_snapshot(symbol)
    if not snap:
        return JSONResponse({"ok": False, "error": f"'{symbol.upper()}' did not resolve to any price data."}, status_code=400)
    items = storage.add_holding_symbol(symbol, notes, tags)
    return JSONResponse({"ok": True, "holdings": items})


@app.post("/api/holdings/remove")
def remove_holding(symbol: str = Form(...)):
    items = storage.remove_holding_symbol(symbol)
    return JSONResponse({"ok": True, "holdings": items})


@app.get("/playbook", response_class=HTMLResponse)
def playbook_page(request: Request):
    context = base_context(request, "playbook")
    context.update({"entries": storage.load_playbook_entries(), "watchlist": storage.watchlist_symbols()})
    return templates.TemplateResponse(request, "playbook.html", context)


@app.post("/api/playbook/add")
def add_playbook_entry(text: str = Form(...), symbol: str = Form("")):
    entry = storage.append_playbook_entry(text, symbol or None)
    return JSONResponse({"ok": True, "entry": entry})


@app.get("/scan-history", response_class=HTMLResponse)
def scan_history_page(request: Request, scan: str | None = None, compare: str | None = None, track: str | None = None):
    snapshots = storage.list_scan_history()
    context = base_context(request, "scan-history")
    context.update({"snapshots": snapshots, "selected": scan, "payload": None, "payload_items": [], "diff": None, "forward": None})

    if scan:
        path = config.SCAN_HISTORY_DIR / scan
        if path.exists():
            context["payload"] = storage.load_scan_history(path)
            context["payload_items"] = context["payload"].get("items", [])

    if compare and scan:
        older_path = config.SCAN_HISTORY_DIR / compare
        newer_path = config.SCAN_HISTORY_DIR / scan
        if older_path.exists() and newer_path.exists():
            older = storage.load_scan_history(older_path)
            newer = storage.load_scan_history(newer_path)
            context["diff"] = storage.diff_scan_history(older, newer)
            context["compare"] = compare

    if track:
        path = config.SCAN_HISTORY_DIR / track
        if path.exists():
            payload = storage.load_scan_history(path)
            context["forward"] = storage.compute_forward_performance(payload)
            context["tracked"] = track

    return templates.TemplateResponse(request, "scan_history.html", context)


@app.post("/api/scan-history/auto-save")
def auto_save_scan():
    watchlist = storage.watchlist_symbols()
    scan_rows = build_watchlist_scan(watchlist)
    path = storage.save_scan_history_once_per_day(scan_rows, label="auto")
    return JSONResponse({"ok": True, "saved_as": path.name if path else None, "already_saved_today": path is None})


_LAST_PAPER_RUN: dict[str, Any] = {}


@app.get("/paper-trading", response_class=HTMLResponse)
def paper_trading_page(request: Request):
    summary = get_portfolio_summary()
    equity_points = load_equity_curve()
    context = base_context(request, "paper-trading")
    context.update(
        {
            "summary": summary,
            "trades": load_trades(limit=50),
            "equity_curve": {
                "dates": [p["date"] for p in equity_points],
                "equity": [p["equity"] for p in equity_points],
                "benchmark": [p.get("benchmark_equity") for p in equity_points],
            },
            "last_run_decisions": _LAST_PAPER_RUN.get("decisions"),
        }
    )
    return templates.TemplateResponse(request, "paper_trading.html", context)


@app.post("/api/paper-trading/run")
def paper_trading_run(force: bool = False):
    result = run_daily_cycle(force=force)
    _LAST_PAPER_RUN["decisions"] = result.get("decisions", [])
    return JSONResponse(result)


@app.post("/api/paper-trading/reset")
def paper_trading_reset():
    reset_portfolio()
    _LAST_PAPER_RUN.clear()
    return JSONResponse({"ok": True})
