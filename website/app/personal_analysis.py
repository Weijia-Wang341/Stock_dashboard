"""Your own code-level price-action rules and scoring tweaks.

The scan imports two hooks from this file:

- `custom_technical_score(snapshot)` — return extra points added to the swing score.
- `custom_technical_notes(snapshot)` — return extra notes shown in "why it matters" and
  the deep-dive page.

This is the place for discretionary, programmatic rules (Al Brooks study notes, journal
observations, pattern checks) that are easier to express in code than in the free-form
Playbook & Notes page. If you don't want extra rules yet, leave these returning empty.
"""

from __future__ import annotations

from typing import Any

import pandas as pd


def custom_technical_score(snapshot: dict[str, Any]) -> int:
    score = 0
    history = snapshot.get("history")
    if not isinstance(history, pd.DataFrame) or len(history) < 10:
        return score

    recent = history.tail(3)
    if (recent["close"] > recent["open"]).all() and snapshot.get("close", 0) > snapshot.get("ema20", 10**9):
        score += 1
    return score


def custom_technical_notes(snapshot: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    history = snapshot.get("history")
    if not isinstance(history, pd.DataFrame) or len(history) < 10:
        return notes

    recent = history.tail(3)
    if (recent["close"] > recent["open"]).all() and snapshot.get("close", 0) > snapshot.get("ema20", 10**9):
        notes.append("personal rule: three recent bull bars above EMA20")
    return notes
