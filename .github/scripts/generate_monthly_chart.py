#!/usr/bin/env python3
"""Generate a dark-themed 12-month monthly GitHub contributions bar chart SVG."""

import datetime as dt
import html
import json
import os
import pathlib
import sys
import urllib.request

GRAPHQL_URL = "https://api.github.com/graphql"
QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""


def fetch_contributions(username: str, token: str, start: dt.datetime, end: dt.datetime) -> dict:
    payload = json.dumps({
        "query": QUERY,
        "variables": {
            "login": username,
            "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "monthly-contributions-chart",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    if "errors" in body:
        raise RuntimeError(f"GitHub GraphQL errors: {body['errors']}")

    return body["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def build_monthly_series(calendar: dict, today: dt.date) -> tuple[list[tuple[str, int]], int]:
    # Build ordered list of the last 12 calendar months ending with current month
    months = []
    year, month = today.year, today.month
    for _ in range(12):
        months.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    months.reverse()

    buckets = {ym: 0 for ym in months}
    total = 0
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            d = dt.date.fromisoformat(day["date"])
            key = (d.year, d.month)
            if key in buckets:
                count = int(day["contributionCount"])
                buckets[key] += count
                total += count

    series = []
    prev_year = None
    for y, m in months:
        label = dt.date(y, m, 1).strftime("%b")
        if prev_year is None or y != prev_year:
            label = f"{label} '{str(y)[2:]}"
        prev_year = y
        series.append((label, buckets[(y, m)]))

    return series, total


def render_svg(username: str, series: list[tuple[str, int]], total: int) -> str:
    width, height = 920, 300
    pad_left, pad_right = 56, 30
    pad_top, pad_bottom = 70, 56
    chart_w = width - pad_left - pad_right
    chart_h = height - pad_top - pad_bottom

    max_val = max((v for _, v in series), default=0)
    # Round Y-axis ceiling up to a clean multiple of 4 or 10
    if max_val <= 4:
        y_max = 4
    elif max_val <= 20:
        y_max = ((max_val + 3) // 4) * 4
    else:
        step = 10 if max_val <= 80 else (20 if max_val <= 160 else 50)
        y_max = ((max_val + step - 1) // step) * step

    grid_lines = []
    for i in range(5):
        frac = i / 4
        y = pad_top + chart_h - (frac * chart_h)
        tick = int(round(frac * y_max))
        grid_lines.append(
            f'<line x1="{pad_left}" y1="{y:.1f}" x2="{width - pad_right}" y2="{y:.1f}" '
            f'stroke="#21262d" stroke-width="1" stroke-dasharray="3,4" />'
            f'<text x="{pad_left - 10}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="#6e7681" font-size="11" font-family="ui-monospace, SFMono-Regular, Menlo, monospace">{tick}</text>'
        )

    slot_w = chart_w / len(series)
    bar_w = min(44, slot_w * 0.58)
    bars = []
    for idx, (label, val) in enumerate(series):
        cx = pad_left + idx * slot_w + slot_w / 2
        x = cx - bar_w / 2
        bar_h = (val / y_max) * chart_h if y_max > 0 else 0
        if val > 0 and bar_h < 4:
            bar_h = 4
        y = pad_top + chart_h - bar_h
        is_peak = val == max_val and max_val > 0
        fill = "url(#barPeak)" if is_peak else "url(#barGrad)"

        if val > 0:
            bars.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
                f'rx="5" fill="{fill}" />'
            )
            label_color = "#7dd3fc" if is_peak else "#cbd5e1"
            bars.append(
                f'<text x="{cx:.1f}" y="{y - 7:.1f}" text-anchor="middle" '
                f'fill="{label_color}" font-size="11" font-weight="600" '
                f'font-family="ui-sans-serif, system-ui, -apple-system, sans-serif">{val}</text>'
            )
        else:
            bars.append(
                f'<rect x="{x:.1f}" y="{pad_top + chart_h - 2:.1f}" width="{bar_w:.1f}" height="2" '
                f'rx="1" fill="#30363d" />'
            )

        bars.append(
            f'<text x="{cx:.1f}" y="{pad_top + chart_h + 22:.1f}" text-anchor="middle" '
            f'fill="#94a3b8" font-size="11" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif">'
            f'{html.escape(label)}</text>'
        )

    safe_user = html.escape(username)
    subtitle = f"{total:,} contributions in the last 12 months (public + private)"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{safe_user} Monthly Contributions">
  <defs>
    <linearGradient id="barGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8" />
      <stop offset="100%" stop-color="#0369a1" stop-opacity="0.88" />
    </linearGradient>
    <linearGradient id="barPeak" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#7dd3fc" />
      <stop offset="100%" stop-color="#0284c7" />
    </linearGradient>
  </defs>

  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" fill="#0d1117" stroke="#30363d" stroke-width="1" />

  <text x="{pad_left}" y="34" fill="#38bdf8" font-size="17" font-weight="700"
        font-family="ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif">
    Monthly Contributions (Last 12 Months)
  </text>
  <text x="{pad_left}" y="52" fill="#8b949e" font-size="12"
        font-family="ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif">
    {html.escape(subtitle)}
  </text>

  <rect x="{width - pad_right - 118}" y="20" width="118" height="26" rx="13" fill="#0f172a" stroke="#1e3a5f" stroke-width="1" />
  <text x="{width - pad_right - 59}" y="37" text-anchor="middle" fill="#7dd3fc" font-size="12" font-weight="600"
        font-family="ui-monospace, SFMono-Regular, Menlo, monospace">
    {total:,} total
  </text>

  {"".join(grid_lines)}
  {"".join(bars)}

  <line x1="{pad_left}" y1="{pad_top + chart_h:.1f}" x2="{width - pad_right}" y2="{pad_top + chart_h:.1f}" stroke="#30363d" stroke-width="1.2" />
</svg>
"""


def main() -> int:
    username = os.environ.get("GITHUB_USERNAME") or os.environ.get("GITHUB_REPOSITORY_OWNER")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_PAT")
    out_path = pathlib.Path(os.environ.get("OUTPUT_PATH", "profile/monthly-contributions.svg"))

    if not username or not token:
        print("Error: GITHUB_USERNAME and GITHUB_TOKEN environment variables are required.", file=sys.stderr)
        return 1

    now = dt.datetime.now(dt.timezone.utc)
    today = now.date()
    # Fetch from the 1st of the month 11 months ago through today
    start_year, start_month = today.year, today.month - 11
    while start_month <= 0:
        start_month += 12
        start_year -= 1
    start = dt.datetime(start_year, start_month, 1, 0, 0, 0, tzinfo=dt.timezone.utc)

    calendar = fetch_contributions(username, token, start, now)
    series, total = build_monthly_series(calendar, today)
    svg = render_svg(username, series, total)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")
    print(f"Wrote {out_path} ({total} total contributions across 12 months)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
