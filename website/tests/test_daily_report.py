from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from unittest.mock import MagicMock, patch
import time

import pytest
from fastapi.testclient import TestClient

from app import daily_brief, daily_report, main, storage
from app.news_analysis import analyze_catalysts, normalize_news
from app.scoring import make_scan_row
from app.strategy import long_swing_plan

NOW = datetime(2026, 9, 8, 12, 0, tzinfo=timezone.utc)


def sample_row(symbol="META", as_of="2026-09-04"):
    snap = {
        "symbol": symbol, "price_as_of": as_of, "close": 105.0,
        "high": 106.0, "low": 102.0, "high_20": 109.0,
        "sma200": 90.0, "sma50": 98.0, "ema20": 104.0, "atr14": 2.0,
        "rsi14": 60.0, "macd_hist": 0.3, "change_pct": 4.0,
        "pullback_to_ema20_pct": 1.0, "relative_volume": 1.5,
        "return_20d": 8.0, "price_action": {"always_in": "long", "bull_score": 3, "bear_score": 0, "notes": ["Bullish signal bar"]},
    }
    with patch("app.scoring.storage.get_tags_for_symbol", return_value=[]):
        return make_scan_row(symbol, snap, {"company_name": "Example Company", "earnings_date": "2026-09-10", "revenue_growth": 0.12}, [], 12, ["Above long-term trend"], "A-watch")


def sample_report(rows=None):
    rows = rows if rows is not None else [sample_row()]
    with patch.object(storage, "watchlist_symbols", return_value=["META"]), patch.object(storage, "holdings_symbols", return_value=["META", "IBM"]), patch.object(daily_brief, "build_watchlist_scan", return_value=rows):
        return daily_brief.build_daily_brief(NOW)


@pytest.mark.parametrize("timestamp,expected", [
    ("2026-09-08T12:00:00+00:00", "2026-09-04"),  # Labor Day weekend
    ("2026-09-09T12:00:00+00:00", "2026-09-08"),
    ("2026-01-20T13:00:00+00:00", "2026-01-16"),  # Winter and MLK holiday
    ("2026-11-27T19:00:00+00:00", "2026-11-27"),  # After an early close
])
def test_last_completed_session(timestamp, expected):
    assert daily_brief.last_completed_session(datetime.fromisoformat(timestamp)) == expected


def test_stale_picks_suppressed_and_missing_holdings_visible():
    report = sample_report([sample_row(as_of="2026-09-03")])
    assert report["top"] == []
    assert report["movers"] == []
    assert report["holdings"][1]["symbol"] == "IBM"
    assert report["holdings"][1]["position_rating"]["rating"] == "Unavailable"
    assert report["warnings"]


def test_current_pick_keeps_conditional_plan_and_earnings_warning():
    report = sample_report()
    row = report["top"][0]
    plan = row["swing_plan"]
    assert plan["stop"] < plan["entry"] < plan["target"]
    assert plan["target"] == pytest.approx(plan["entry"] + 2 * (plan["entry"] - plan["stop"]))
    assert "Earnings within 2 day(s)" in row["earnings_warning"]
    assert long_swing_plan({})["entry"] is None


def article(**changes):
    item = {"title": "Company raises revenue guidance", "publisher": "Reuters", "link": "https://www.reuters.com/business/test", "relatedTickers": ["META"], "providerPublishTime": int((NOW - timedelta(hours=2)).timestamp())}
    return {**item, **changes}


def test_news_filters_timestamp_source_domain_and_symbol():
    items = [article(), article(), article(publisher="Unknown"),
             article(link="https://reuters.com.evil.example/test"),
             article(link="javascript:alert(1)"),
             article(relatedTickers=["IBM"]),
             article(providerPublishTime=int((NOW + timedelta(hours=1)).timestamp())),
             article(providerPublishTime=int((NOW - timedelta(hours=25)).timestamp())),
             article(providerPublishTime="not-a-date")]
    kept = normalize_news(items, "META", NOW)
    assert len(kept) == 1
    analysis = analyze_catalysts(kept)[0]
    assert analysis["topic"] == "Earnings / outlook"
    assert "unconfirmed" in analysis["evidence"]
    assert analyze_catalysts([{"title": "Company paid its suppliers"}])[0]["topic"] == "Company update"


def test_press_releases_are_labeled_and_yahoo_fallback_needs_no_key(monkeypatch):
    from app import data_sources
    news = normalize_news([article(publisher="PR Newswire", link="https://www.prnewswire.com/test")], "META", NOW)
    assert news[0]["source_type"] == "Company press release"
    monkeypatch.delenv("POLYGON_API_KEY", raising=False)
    with patch.object(data_sources, "fetch_json", return_value={"news": [article()]}) as search, patch.object(data_sources, "normalize_news", return_value=news):
        assert data_sources.fetch_news.__wrapped__("META") == news
        search.assert_called_once()


def test_report_roundtrip_html_escape_and_routes(tmp_path):
    report = sample_report()
    report["top"][0]["company_name"] = "<script>alert(1)</script>"
    html_path, json_path = daily_brief.write_daily_brief(report, tmp_path)
    assert "&lt;script&gt;" in html_path.read_text()
    assert "<script>alert" not in html_path.read_text()
    assert "NaN" not in json_path.read_text()
    with patch.object(main, "get_daily_brief", return_value=report), patch.object(storage, "watchlist_symbols", return_value=["META"]):
        client = TestClient(main.app)
        response = client.get("/daily-report")
        assert response.status_code == 200
        assert "Review data first" in response.text
        download = client.get("/daily-report/download")
        assert download.status_code == 200
        assert "attachment" in download.headers["content-disposition"]
        with patch.object(main, "clear_all_caches") as clear:
            assert client.post("/daily-report/refresh", follow_redirects=False).status_code == 303
            clear.assert_called_once()


def test_mail_has_inline_image_and_downloadable_data(tmp_path):
    report = sample_report()
    html_path, json_path = daily_brief.write_daily_brief(report, tmp_path)
    png_path = tmp_path / "daily-report.png"
    png_path.write_bytes(b"test-png")
    settings = daily_report.MailSettings("smtp.qq.com", 465, "sender@example.com", "secret", "sender@example.com", "recipient@example.com")
    msg = daily_report.make_message(report, settings, html_path, json_path, png_path)
    parsed = BytesParser(policy=policy.default).parsebytes(msg.as_bytes())
    parts = list(parsed.walk())
    inline = next(p for p in parts if p.get_content_type() == "image/png")
    html = next(p for p in parts if p.get_content_type() == "text/html")
    assert f'cid:{inline["Content-ID"][1:-1]}' in html.get_content()
    assert {p.get_filename() for p in parsed.iter_attachments()} == {"daily-report.html", "daily-report.json"}
    assert parsed["To"] == "recipient@example.com"
    assert "secret" not in str(parsed)


@pytest.mark.parametrize("port", [465, 587])
def test_smtp_encryption_and_delivery(port):
    settings = daily_report.MailSettings("smtp.example.com", port, "sender@example.com", "secret", "sender@example.com", "recipient@example.com")
    with patch.object(daily_report.smtplib, "SMTP_SSL") as ssl_smtp, patch.object(daily_report.smtplib, "SMTP") as starttls_smtp:
        selected = ssl_smtp if port == 465 else starttls_smtp
        smtp = selected.return_value.__enter__.return_value
        daily_report.deliver_message(MagicMock(), settings)
        smtp.login.assert_called_once_with("sender@example.com", "secret")
        smtp.send_message.assert_called_once()
        assert smtp.starttls.call_count == (1 if port == 587 else 0)


def test_cli_defaults_to_preview_and_preserves_scan_history(tmp_path):
    report = sample_report()
    with patch.object(daily_report, "collect_fresh_report", return_value=report), patch.object(storage, "save_scan_history", return_value=tmp_path / "history.json") as save, patch.object(daily_report, "deliver_message") as send:
        assert daily_report.main(["--output-dir", str(tmp_path)]) == 0
        assert (tmp_path / "daily-report.html").exists()
        save.assert_called_once_with(report["items"], label="daily")
        send.assert_not_called()


def test_email_requires_configuration_without_revealing_values(monkeypatch):
    for key in ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "REPORT_TO"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValueError, match="Missing email settings"):
        daily_report.MailSettings.from_env()


def _send_then_stall(connection, now):
    connection.send({"report": {"completed": True}})
    connection.close()
    time.sleep(30)


def test_finished_report_does_not_wait_for_stuck_provider(monkeypatch):
    monkeypatch.setattr(daily_report, "_collect_worker", _send_then_stall)
    started = time.monotonic()
    assert daily_report.collect_fresh_report(NOW, timeout=10) == {"completed": True}
    assert time.monotonic() - started < 10
