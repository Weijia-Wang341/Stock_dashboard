from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import config


def _split_tags(raw: Any) -> list[str]:
    if raw is None:
        return []
    text = str(raw).strip()
    if not text or text.lower() == "nan":
        return []
    return [t.strip() for t in text.split(",") if t.strip()]


def _join_tags(tags: Any) -> str:
    if isinstance(tags, str):
        return ", ".join(_split_tags(tags))
    if isinstance(tags, (list, tuple, set)):
        return ", ".join(dict.fromkeys(t.strip() for t in tags if str(t).strip()))
    return ""


def _read_symbol_csv(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        df = pd.read_csv(path)
    except Exception:
        return []
    items = []
    for _, row in df.iterrows():
        symbol = str(row["symbol"]).strip().upper()
        if not symbol:
            continue
        items.append(
            {
                "symbol": symbol,
                "notes": str(row.get("notes", "") or ""),
                "tags": _split_tags(row.get("tags", "")),
            }
        )
    return items


def _write_symbol_csv(path: Path, items: list[dict[str, Any]]) -> None:
    rows = [
        {"symbol": item["symbol"], "notes": item.get("notes", ""), "tags": _join_tags(item.get("tags", []))}
        for item in items
    ]
    pd.DataFrame(rows, columns=["symbol", "notes", "tags"]).to_csv(path, index=False)


def load_watchlist() -> list[dict[str, Any]]:
    items = _read_symbol_csv(config.WATCHLIST_CSV)
    if items:
        return items
    return [{"symbol": symbol, "notes": "", "tags": []} for symbol in config.DEFAULT_WATCHLIST]


def watchlist_symbols() -> list[str]:
    return [item["symbol"] for item in load_watchlist()]


def save_watchlist(items: list[dict[str, Any]]) -> None:
    _write_symbol_csv(config.WATCHLIST_CSV, items)


def add_watchlist_symbol(symbol: str, notes: str = "", tags: str | list[str] = "") -> list[dict[str, Any]]:
    symbol = symbol.strip().upper()
    tag_list = _split_tags(tags) if isinstance(tags, str) else list(tags)
    items = load_watchlist()
    existing = next((item for item in items if item["symbol"] == symbol), None)
    if existing is None:
        items.append({"symbol": symbol, "notes": notes, "tags": tag_list})
    else:
        # Re-adding an already-present symbol (e.g. one of the seeded defaults before the
        # watchlist has ever been saved) updates it instead of silently doing nothing —
        # otherwise notes/tags typed alongside it would be dropped with no feedback.
        if notes:
            existing["notes"] = notes
        if tag_list:
            existing["tags"] = tag_list
    save_watchlist(items)
    return items


def remove_watchlist_symbol(symbol: str) -> list[dict[str, Any]]:
    symbol = symbol.strip().upper()
    items = [item for item in load_watchlist() if item["symbol"] != symbol]
    save_watchlist(items)
    return items


def load_holdings() -> list[dict[str, Any]]:
    items = _read_symbol_csv(config.HOLDINGS_CSV)
    if items:
        return items
    return [{"symbol": symbol, "notes": "", "tags": []} for symbol in config.DEFAULT_HOLDINGS]


def holdings_symbols() -> list[str]:
    return [item["symbol"] for item in load_holdings()]


def save_holdings(items: list[dict[str, Any]]) -> None:
    _write_symbol_csv(config.HOLDINGS_CSV, items)


def add_holding_symbol(symbol: str, notes: str = "", tags: str | list[str] = "") -> list[dict[str, Any]]:
    symbol = symbol.strip().upper()
    tag_list = _split_tags(tags) if isinstance(tags, str) else list(tags)
    items = load_holdings()
    existing = next((item for item in items if item["symbol"] == symbol), None)
    if existing is None:
        items.append({"symbol": symbol, "notes": notes, "tags": tag_list})
    else:
        if notes:
            existing["notes"] = notes
        if tag_list:
            existing["tags"] = tag_list
    save_holdings(items)
    return items


def remove_holding_symbol(symbol: str) -> list[dict[str, Any]]:
    symbol = symbol.strip().upper()
    items = [item for item in load_holdings() if item["symbol"] != symbol]
    save_holdings(items)
    return items


def update_watchlist_tags(symbol: str, tags: str | list[str]) -> list[dict[str, Any]]:
    symbol = symbol.strip().upper()
    items = load_watchlist()
    for item in items:
        if item["symbol"] == symbol:
            item["tags"] = _split_tags(tags) if isinstance(tags, str) else list(tags)
    save_watchlist(items)
    return items


def update_holding_tags(symbol: str, tags: str | list[str]) -> list[dict[str, Any]]:
    symbol = symbol.strip().upper()
    items = load_holdings()
    for item in items:
        if item["symbol"] == symbol:
            item["tags"] = _split_tags(tags) if isinstance(tags, str) else list(tags)
    save_holdings(items)
    return items


def get_tags_for_symbol(symbol: str) -> list[str]:
    symbol = symbol.strip().upper()
    for item in load_watchlist() + load_holdings():
        if item["symbol"] == symbol and item.get("tags"):
            return item["tags"]
    return []


def all_known_tags() -> list[str]:
    tags: set[str] = set(config.SUGGESTED_TAGS)
    for item in load_watchlist() + load_holdings():
        tags.update(item.get("tags", []))
    return sorted(tags)


def is_valid_number(value: Any) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating)) and not pd.isna(value)


def load_put_call_ratios() -> dict[str, float]:
    source = config.DATA_DIR / "put_call_ratios.csv"
    if not source.exists():
        return {}
    try:
        df = pd.read_csv(source)
    except Exception:
        return {}
    if not {"symbol", "put_call_ratio"}.issubset(set(df.columns)):
        return {}
    ratios: dict[str, float] = {}
    for _, row in df.iterrows():
        symbol = str(row["symbol"]).strip().upper()
        value = row["put_call_ratio"]
        if symbol and is_valid_number(value):
            ratios[symbol] = float(value)
    return ratios


def get_put_call_ratio(symbol: str) -> float:
    return load_put_call_ratios().get(symbol.strip().upper(), np.nan)


def serialize_scan_rows(scan_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    serializable = []
    for row in scan_rows:
        item = {}
        for key, value in row.items():
            if isinstance(value, pd.DataFrame):
                continue
            if isinstance(value, (np.integer, np.floating)):
                value = float(value)
            if isinstance(value, float) and np.isnan(value):
                value = None
            item[key] = value
        serializable.append(item)
    return serializable


def save_scan_history(scan_rows: list[dict[str, Any]], label: str = "dashboard") -> Path:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    path = config.SCAN_HISTORY_DIR / f"{label}_{ts}.json"
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "label": label,
        "items": serialize_scan_rows(scan_rows),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def save_scan_history_once_per_day(scan_rows: list[dict[str, Any]], label: str = "auto") -> Path | None:
    """Auto-save at most one snapshot per calendar day for a given label."""
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    existing = list(config.SCAN_HISTORY_DIR.glob(f"{label}_{today}_*.json"))
    if existing:
        return None
    return save_scan_history(scan_rows, label=label)


def list_scan_history() -> list[Path]:
    if not config.SCAN_HISTORY_DIR.exists():
        return []
    return sorted(config.SCAN_HISTORY_DIR.glob("*.json"), reverse=True)


def load_scan_history(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def diff_scan_history(older: dict[str, Any], newer: dict[str, Any]) -> dict[str, Any]:
    older_items = {item["symbol"]: item for item in older.get("items", [])}
    newer_items = {item["symbol"]: item for item in newer.get("items", [])}
    added = sorted(set(newer_items) - set(older_items))
    dropped = sorted(set(older_items) - set(newer_items))
    score_changes = []
    for symbol in sorted(set(older_items) & set(newer_items)):
        old_score = older_items[symbol].get("score")
        new_score = newer_items[symbol].get("score")
        if old_score != new_score:
            score_changes.append({"symbol": symbol, "old_score": old_score, "new_score": new_score})
    return {"added": added, "dropped": dropped, "score_changes": score_changes}


def compute_forward_performance(scan_payload: dict[str, Any]) -> list[dict[str, Any]]:
    """For a previously saved scan, compare each candidate's saved close to the current
    price so predictions can be tracked over time."""
    from .data_sources import get_price_snapshot  # local import avoids a cycle at module load

    rows = []
    for item in scan_payload.get("items", []):
        symbol = item.get("symbol")
        saved_close = item.get("close")
        if not symbol or not is_valid_number(saved_close):
            continue
        current = get_price_snapshot(symbol)
        current_close = current.get("close") if current else None
        forward_return = None
        if is_valid_number(current_close) and saved_close:
            forward_return = ((current_close / saved_close) - 1.0) * 100
        rows.append(
            {
                "symbol": symbol,
                "setup": item.get("setup"),
                "score": item.get("score"),
                "saved_close": saved_close,
                "current_close": current_close,
                "forward_return_pct": forward_return,
            }
        )
    return rows


def _notes_path(symbol: str) -> Path:
    return config.NOTES_DIR / f"{symbol.strip().upper()}.json"


def get_notes(symbol: str) -> dict[str, str]:
    path = _notes_path(symbol)
    if not path.exists():
        return {"thesis": "", "earnings_notes": "", "news_notes": "", "updated_at": ""}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"thesis": "", "earnings_notes": "", "news_notes": "", "updated_at": ""}


def save_notes(symbol: str, thesis: str = "", earnings_notes: str = "", news_notes: str = "") -> dict[str, str]:
    payload = {
        "thesis": thesis,
        "earnings_notes": earnings_notes,
        "news_notes": news_notes,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    _notes_path(symbol).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def append_playbook_entry(text: str, symbol: str | None = None) -> dict[str, Any]:
    entry = {
        "date": datetime.now(timezone.utc).isoformat(),
        "symbol": symbol.strip().upper() if symbol else None,
        "text": text.strip(),
    }
    with config.PLAYBOOK_JSONL.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return entry


def load_playbook_entries(limit: int = 200) -> list[dict[str, Any]]:
    if not config.PLAYBOOK_JSONL.exists():
        return []
    entries = []
    with config.PLAYBOOK_JSONL.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except Exception:
                continue
    entries.sort(key=lambda e: e.get("date", ""), reverse=True)
    return entries[:limit]
