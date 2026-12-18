from __future__ import annotations

import json
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from html import escape
from pathlib import Path
from typing import Any

from . import config


def format_pct(value: Any) -> str:
    if value is None or (isinstance(value, float) and value != value):
        return "n/a"
    try:
        return f"{float(value):.2f}%"
    except Exception:
        return "n/a"


def format_number(value: Any, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and value != value):
        return "n/a"
    try:
        return f"{float(value):,.{digits}f}"
    except Exception:
        return "n/a"


def export_report(scan_rows: list[dict[str, Any]], mode: str, output_dir: str | None = None) -> Path:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    report_path = Path(output_dir or config.REPORTS_DIR) / f"{mode}_{ts}.json"
    report_path.parent.mkdir(exist_ok=True, parents=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "items": scan_rows,
    }
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return report_path


def export_html_report(scan_rows: list[dict[str, Any]], mode: str, output_dir: str | None = None) -> Path:
    html_path = (Path(output_dir or config.REPORTS_DIR) / f"{mode}_report.html").resolve()
    html_path.parent.mkdir(exist_ok=True, parents=True)

    rows_html = ""
    for item in scan_rows:
        reasons = escape(" | ".join(item.get("reasons", [])))
        rows_html += (
            f"<tr><td>{escape(str(item['symbol']))}</td>"
            f"<td>{format_pct(item.get('change_pct'))}</td>"
            f"<td>{format_number(item.get('rsi14'), 1)}</td>"
            f"<td>{escape(str(item.get('setup', 'n/a')))}</td>"
            f"<td>{reasons}</td></tr>"
        )

    html = f"""
    <html><body>
      <h1>Daily Watchlist Report</h1>
      <p>Mode: {mode}</p>
      <p>Generated at: {datetime.now(timezone.utc).isoformat()}</p>
      <table>
        <tr><th>Symbol</th><th>Change</th><th>RSI</th><th>Setup</th><th>Why it matters</th></tr>
        {rows_html}
      </table>
    </body></html>
    """
    html_path.write_text(html, encoding="utf-8")
    return html_path


def send_email(report_path: Path, email_address: str, mode: str) -> bool:
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USERNAME", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from = os.getenv("SMTP_FROM", smtp_user).strip()
    if not all([smtp_host, smtp_user, smtp_password, email_address]):
        return False

    msg = EmailMessage()
    msg["Subject"] = f"Daily Watchlist Report ({mode})"
    msg["From"] = smtp_from
    msg["To"] = email_address
    msg.set_content(f"Daily watchlist report attached from {report_path.name}")

    with report_path.open("rb") as fh:
        msg.add_attachment(fh.read(), maintype="application", subtype="json", filename=report_path.name)

    context = ssl.create_default_context()
    with smtplib.SMTP(smtp_host, smtp_port) as smtp:
        smtp.starttls(context=context)
        smtp.login(smtp_user, smtp_password)
        smtp.send_message(msg)
    return True
