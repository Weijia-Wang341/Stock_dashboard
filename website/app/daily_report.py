"""Run with: python -m app.daily_report --screenshot [--send]."""

from __future__ import annotations

import argparse
import multiprocessing
import os
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from html import escape
from pathlib import Path

from . import config, storage
from .cache import clear_all_caches
from .daily_brief import NEW_YORK, build_daily_brief, write_daily_brief


def _collect_worker(connection, now: datetime) -> None:
    try:
        clear_all_caches()
        connection.send({"report": build_daily_brief(now)})
    except Exception as exc:
        connection.send({"error": type(exc).__name__})
    finally:
        connection.close()


def collect_fresh_report(now: datetime, timeout: int = 180) -> dict:
    # Isolate provider threads so late yfinance calls cannot keep a finished cron job alive.
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_collect_worker, args=(sender, now))
    process.start()
    sender.close()
    try:
        if not receiver.poll(timeout):
            raise TimeoutError("Report data collection exceeded three minutes; no email was sent.")
        result = receiver.recv()
        if "error" in result:
            raise RuntimeError(f"Report generation failed ({result['error']}); no email was sent.")
        return result["report"]
    finally:
        receiver.close()
        process.join(timeout=1)
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)
        if process.is_alive():
            process.kill()
            process.join()


@dataclass(frozen=True)
class MailSettings:
    host: str
    port: int
    username: str
    password: str
    sender: str
    recipient: str

    @classmethod
    def from_env(cls) -> "MailSettings":
        required = ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "REPORT_TO")
        missing = [key for key in required if not os.getenv(key, "").strip()]
        if missing:
            raise ValueError("Missing email settings: " + ", ".join(missing) + ". See DAILY_REPORT_SETUP.md.")
        username = os.environ["SMTP_USERNAME"].strip()
        sender = os.getenv("SMTP_FROM", "").strip() or username
        recipient = os.environ["REPORT_TO"].strip()
        for address in (sender, recipient):
            parsed = Address(addr_spec=address)
            if not parsed.username or not parsed.domain:
                raise ValueError("SMTP_FROM and REPORT_TO must each contain one complete email address.")
        port = int(os.getenv("SMTP_PORT", "465"))
        if port not in {465, 587}:
            raise ValueError("Use SMTP_PORT 465 (TLS) or 587 (STARTTLS).")
        return cls(os.environ["SMTP_HOST"].strip(), port, username, os.environ["SMTP_PASSWORD"].strip(), sender, recipient)


def screenshot_report(html_path: Path, png_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1100, "height": 1400}, device_scale_factor=1, color_scheme="light")
            # Reports are self-contained; source links are clickable but no remote content is loaded.
            page.route("http://**/*", lambda route: route.abort())
            page.route("https://**/*", lambda route: route.abort())
            page.goto(html_path.resolve().as_uri(), wait_until="load", timeout=30_000)
            page.locator(".daily-brief h1").wait_for()
            page.screenshot(path=str(png_path), full_page=True)
        finally:
            browser.close()


def make_message(report: dict, settings: MailSettings, html_path: Path, json_path: Path, png_path: Path | None) -> EmailMessage:
    msg = EmailMessage()
    prefix = "DATA CHECK - " if report["warnings"] else ""
    msg["Subject"] = f"{prefix}Daily Stock Report - {report['generated_ny']}"
    msg["From"], msg["To"] = settings.sender, settings.recipient
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    msg["Message-ID"] = make_msgid()
    picks = ", ".join(row["symbol"] for row in report["top"]) or "No qualifying setups"
    summary = f"{report['generated_ny']}\nLong-swing review: {picks}\nLatest completed US session: {report['expected_session']}. Daily bars, not live premarket quotes."
    if report["warnings"]:
        summary += "\nData checks:\n" + "\n".join(report["warnings"])
    msg.set_content(summary + "\n\nThe full HTML and data reports are attached.")
    cid = make_msgid()
    preview = f'<img src="cid:{cid[1:-1]}" alt="Daily stock report screenshot" style="display:block;width:100%;max-width:1100px;height:auto;">' if png_path else ""
    msg.add_alternative(f'<html><body><h2>Daily Stock Report</h2><p>{escape(summary).replace(chr(10), "<br>")}</p><p>Full HTML and data reports are attached.</p>{preview}</body></html>', subtype="html")
    if png_path:
        msg.get_payload()[-1].add_related(png_path.read_bytes(), maintype="image", subtype="png", cid=cid, filename=png_path.name, disposition="inline")
    for path, maintype, subtype in ((html_path, "text", "html"), (json_path, "application", "json")):
        msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)
    return msg


def deliver_message(msg: EmailMessage, settings: MailSettings) -> None:
    context = ssl.create_default_context()
    if settings.port == 465:
        connection = smtplib.SMTP_SSL(settings.host, settings.port, timeout=30, context=context)
    else:
        connection = smtplib.SMTP(settings.host, settings.port, timeout=30)
    # Do not retry after SMTP submission: a dropped acknowledgement can mean delivery succeeded.
    with connection as smtp:
        if settings.port == 587:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
        smtp.login(settings.username, settings.password)
        smtp.send_message(msg)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a fresh daily stock report; no localhost server required.")
    parser.add_argument("--send", action="store_true", help="Send to REPORT_TO using SMTP credentials from environment variables.")
    parser.add_argument("--screenshot", action="store_true", help="Render a PNG using Playwright Chromium.")
    parser.add_argument("--output-dir", type=Path, help="Artifact directory (defaults to a new timestamped reports directory).")
    args = parser.parse_args(argv)
    settings = MailSettings.from_env() if args.send else None
    now = datetime.now(timezone.utc)
    folder = args.output_dir or config.REPORTS_DIR / now.astimezone(NEW_YORK).strftime("%Y-%m-%d_%H%M%S")
    report = collect_fresh_report(now)
    html_path, json_path = write_daily_brief(report, folder)
    history_path = storage.save_scan_history(report["items"], label="daily")
    print(f"Report: {html_path}\nSnapshot: {json_path}\nScan history: {history_path}")
    png_path = folder / "daily-report.png" if args.screenshot else None
    if png_path:
        screenshot_report(html_path, png_path)
        print(f"Screenshot: {png_path}")
    if settings:
        deliver_message(make_message(report, settings, html_path, json_path, png_path), settings)
        print("SMTP server accepted the message. Check the recipient inbox or spam folder.")
    else:
        print("Preview only; no email sent. Use --send after configuring SMTP.")
    if report["available_count"] == 0:
        print("No price data was available. This is a data-failure report, not a successful scan.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
