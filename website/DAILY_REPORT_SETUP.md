# Daily report at 8 a.m. New York time

The report job fetches fresh data directly. It does not need Streamlit, uvicorn, a
browser tab, or a running Mac. The supplied GitHub Actions workflow starts every day at
08:00 in `America/New_York`, automatically following EST/EDT. Delivery follows report
generation. GitHub schedules can be delayed or occasionally dropped, so this is not
a guaranteed exact-minute email service.

The workflow has been prepared locally. It is **not active** until the files are on a
GitHub repository's default branch and the email secrets below are configured.

## One-time setup with QQ Mail

1. Put this project in a **private GitHub repository**. This downloaded folder currently
   has no Git remote. Include `.github/workflows/daily-stock-report.yml`, `website/app`,
   `website/templates`, `website/static`, both website requirements files, and your
   `website/data/watchlist.csv` and `website/data/holdings.csv`. Keep the folder structure.
   The workflow belongs at the repository root under `.github/workflows`, not inside
   `website`. Do not upload `.env`, virtual environments, notes, or old reports; the
   root `.gitignore` excludes those for Git uploads.
2. In QQ Mail settings, enable SMTP access and generate an **authorization code**
   (`授权码`). This is different from your QQ login password. Keep it private.
3. In GitHub, open the repository's **Settings > Secrets and variables > Actions**.
   Add these repository **secrets**:

   | Name | Value |
   | --- | --- |
   | `SMTP_USERNAME` | `your-account@qq.com` if sending from the same QQ account |
   | `SMTP_PASSWORD` | Your QQ SMTP authorization code |
   | `REPORT_TO` | `your-account@qq.com` |
   | `SMTP_FROM` | Optional; defaults to `SMTP_USERNAME` |

   The workflow defaults to `smtp.qq.com`, port `465`, encrypted TLS. To send from
   another provider, set repository **variables** `SMTP_HOST` and `SMTP_PORT` and
   that provider's credentials. Port 587 uses STARTTLS. `POLYGON_API_KEY` is optional;
   without it, trusted news is retrieved through Yahoo search.
4. Open **Actions > Daily stock report > Run workflow**. Leave **send_email** off
   for the first preview. Download the generated artifact and inspect the HTML/PNG.
   Run again with **send_email** enabled to test delivery, including QQ's spam folder.
5. Once those checks pass, the default-branch schedule handles daily runs. Enable
   GitHub's failed-workflow email notifications so delivery or data failures are visible.

No subscription or paid model API is used. GitHub Free currently includes **2,000
private-repository Actions minutes/month and 500 MB artifact storage**. A single daily
Linux run is expected to fit that allowance, but actual time, other workflows, and storage
share the quota. Artifacts expire after 14 days to limit storage. Keep paid Actions usage
blocked in account billing if you require a strict zero-cost setup.

QQ may restrict SMTP account access or delivery from a new cloud IP; the first real send
is necessary to verify your account. Avoid rerunning a successful send unless you want a
second email. There is no automatic retry after SMTP submission because a lost server
acknowledgement could otherwise cause duplicate messages.

## Run a report locally

From your current project:

```bash
cd ~/not-financial-advice-main/website
../.venv313/bin/python -m pip install -r requirements_report.txt
../.venv313/bin/python -m playwright install chromium
../.venv313/bin/python -m app.daily_report --screenshot
```

This creates a new timestamped directory in `website/reports/`, containing HTML, PNG
and JSON, and adds a scan snapshot to `website/data/scan_history/`. It sends nothing.

For local email, set these values in the root `.env` (already excluded from Git):

```dotenv
SMTP_HOST=smtp.qq.com
SMTP_PORT=465
SMTP_USERNAME=your-account@qq.com
SMTP_PASSWORD=YOUR_QQ_SMTP_AUTHORIZATION_CODE
REPORT_TO=your-account@qq.com
```

Then run:

```bash
../.venv313/bin/python -m app.daily_report --screenshot --send
```

Local cron can call the same command, but the Mac must be awake and connected. The
GitHub workflow is the option that also works while your Mac is off.

## What gets saved, and what gets refreshed

- Every job starts with empty caches and refetches your watchlist and holdings.
- Data collection has a three-minute deadline in a separate process. Once the report
  data is ready, late provider calls are stopped so they cannot keep the job running.
- The email has a screenshot inline, with the full HTML and JSON attached. Some email
  apps hide inline images; the HTML attachment is the readable fallback.
- GitHub jobs run on temporary machines. Downloadable artifacts are kept for 14 days;
  the email attachments provide longer-lived copies subject to your mailbox storage.
  They are not automatically copied back to your Mac's Scan History. To view a cloud
  scan locally, place the artifact's `daily_*.json` scan snapshot in
  `website/data/scan_history/`. The full `daily-report.json` is a different report format.
- GitHub uses the watchlist and holdings CSV files **committed to GitHub**. Changes made
  on localhost must be uploaded/committed before the next cloud run to take effect.
- The website's **Daily Report** page is available at `/daily-report`. It has a 15-minute
  in-process cache; Refresh report clears it. This page does not send email.
- At 8 a.m., daily stock bars generally describe the previous completed market session.
  This report does not fetch live premarket quotes. It prints the price date and checks
  it against the exchange calendar, including weekends and holidays. During market hours,
  the latest daily bar may be incomplete.

## Analysis and customization

- The five top setups require A/B screening scores, a qualifying long-swing condition,
  and a sufficiently current price date. No qualifying candidates is a valid result.
- `app/strategy.py` contains `long_swing_plan`: a bull-trend pullback or a breakout/retest,
  with a trigger, invalidation and a 2R arithmetic reference. These are conditional
  scenarios, not price forecasts. They do not confirm an intraday entry or model fills.
- `app/personal_analysis.py` remains the place to add your technical experience to
  `custom_technical_score` and `custom_technical_notes`.
- `app/news_analysis.py` contains permitted source domains, publisher aliases and the
  news topic/review rules. `app/config.py` contains `TRUSTED_NEWS_SOURCES` and the 24-hour
  window. Articles need an allowed publisher/domain, an explicit matching ticker, and a
  valid timestamp within the window. PR Newswire/Business Wire are labeled company
  releases separately from reporting. No eligible result can mean incomplete coverage.
- News context is based on titles/provider descriptions; it does not claim to read a
  paywalled full article. Each item links to its source. A possible catalyst is not a
  proven explanation for a stock's move, especially if published after that move.
- FA metrics are provider snapshots with unverified reporting periods. A future FA
  upgrade should compare dated quarterly filings, estimates, guidance and cash flow.
  Single growth figures cannot establish continuous earnings growth.
- Ratings are rule-based and have no measured win probability. To improve accuracy,
  retain dated signals and measure later returns/drawdown against SPY, using only data
  available when each signal was generated. No backtesting page has been added.

References: [GitHub schedule and timezone behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule),
[GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions),
[Tencent email SMTP settings](https://intl.cloud.tencent.com/zh/document/product/1266/71700),
[yfinance Search](https://ranaroussi.github.io/yfinance/reference/api/yfinance.Search.html).
