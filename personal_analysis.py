from __future__ import annotations

from typing import Any

import pandas as pd


def custom_technical_score(snapshot: dict[str, Any]) -> int:
    """Return extra points for your personal setup rules."""
    score = 0
    history = snapshot.get("history")
    if not isinstance(history, pd.DataFrame) or len(history) < 10:
        return score

    recent = history.tail(3)
    if (recent["close"] > recent["open"]).all() and snapshot.get("close", 0) > snapshot.get("ema20", 10**9):
        score += 1
    return score


def custom_technical_notes(snapshot: dict[str, Any]) -> list[str]:
    """Add your own price-action notes to the dashboard.

    This is the safest place to encode observations from your journal, Al Brooks
    study notes, or discretionary patterns you want the dashboard to watch for.
    """
    notes = []
    history = snapshot.get("history")
    if not isinstance(history, pd.DataFrame) or len(history) < 10:
        return notes

    recent = history.tail(3)
    if (recent["close"] > recent["open"]).all() and snapshot.get("close", 0) > snapshot.get("ema20", 10**9):
        notes.append("personal rule: three recent bull bars above EMA20")
    return notes
