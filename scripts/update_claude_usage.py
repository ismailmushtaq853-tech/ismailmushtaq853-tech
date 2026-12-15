#!/usr/bin/env python3
"""Fetch current-month Anthropic API token usage and render an SVG bar."""

import html
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TOKEN_CAP = 1_000_000
API_URL = "https://api.anthropic.com/v1/organizations/usage_report/messages"
OUTPUT = Path("claude-usage.svg")


def token_count(value, field):
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Invalid token count in {field}")
    return value


def fetch_monthly_tokens(api_key, start, end):
    total = 0
    page = None

    while True:
        params = {
            "bucket_width": "1d",
            "starting_at": start.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "ending_at": end.isoformat(timespec="seconds").replace("+00:00", "Z"),
        }
        if page:
            params["page"] = page

        request = Request(
            f"{API_URL}?{urlencode(params)}",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "accept": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=30) as response:
                payload = json.load(response)
        except HTTPError as error:
            raise RuntimeError(f"Anthropic API returned HTTP {error.code}") from error

        buckets = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(buckets, list):
            raise ValueError("Anthropic API response is missing its data array")

        for bucket in buckets:
            results = bucket.get("results") if isinstance(bucket, dict) else None
            if not isinstance(results, list):
                raise ValueError("Anthropic API response contains an invalid bucket")
            for result in results:
                if not isinstance(result, dict):
                    raise ValueError("Anthropic API response contains an invalid result")
                total += token_count(result.get("uncached_input_tokens"), "uncached_input_tokens")
                total += token_count(result.get("cache_read_input_tokens"), "cache_read_input_tokens")
                total += token_count(result.get("output_tokens"), "output_tokens")
                cache_creation = result.get("cache_creation") or {}
                if not isinstance(cache_creation, dict):
                    raise ValueError("Invalid token count in cache_creation")
                total += sum(
                    token_count(value, f"cache_creation.{key}")
                    for key, value in cache_creation.items()
                )

        if not payload.get("has_more"):
            return total
        page = payload.get("next_page")
        if not isinstance(page, str) or not page:
            raise ValueError("Anthropic API indicated another page without a cursor")


def render_svg(total, month):
    ratio = total / TOKEN_CAP
    fill_width = round(500 * min(ratio, 1))
    percent = html.escape(f"{ratio:.1%}")
    used = html.escape(f"{total:,}")
    month = html.escape(month)
    cap = f"{TOKEN_CAP:,}"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="560" height="116" viewBox="0 0 560 116" role="img" aria-labelledby="title desc">
  <title id="title">Claude API token usage</title>
  <desc id="desc">{used} tokens used out of {cap} for {month}, {percent}.</desc>
  <rect width="560" height="116" rx="12" fill="#f6f5f4"/>
  <text x="24" y="31" font-family="Arial, sans-serif" font-size="16" font-weight="700" fill="#292524">Claude API usage · {month}</text>
  <text x="24" y="52" font-family="Arial, sans-serif" font-size="13" fill="#57534e">{used} / {cap} tokens · {percent}</text>
  <rect x="24" y="68" width="512" height="18" rx="9" fill="#e7e5e4"/>
  <rect x="24" y="68" width="{fill_width}" height="18" rx="9" fill="#d97757"/>
  <text x="24" y="105" font-family="Arial, sans-serif" font-size="11" fill="#78716c">Current month · Anthropic API, not Claude.ai plan usage</text>
</svg>
'''


def main():
    api_key = os.environ.get("CLAUDE_ADMIN_API_KEY")
    if not api_key:
        raise RuntimeError("Set the CLAUDE_ADMIN_API_KEY GitHub Actions secret")

    now = datetime.now(timezone.utc)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = fetch_monthly_tokens(api_key, start, now)
    OUTPUT.write_text(render_svg(total, now.strftime("%B %Y")), encoding="utf-8")
    print(f"Updated usage bar: {total:,} tokens for {now.strftime('%B %Y')}.")


if __name__ == "__main__":
    main()
