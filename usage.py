"""Download OpenRouter's daily token usage per model (the data behind openrouter.ai/rankings).

Uses GET /api/v1/datasets/rankings-daily: for each UTC day, the top 50 public models by
total tokens (prompt + completion), plus one `other` row that sums every model outside
the top 50. Needs an OpenRouter API key in the OPENROUTER_API_KEY environment variable.

Results are merged into one file, data/usage/rankings_daily.csv
(date, model_permaslug, total_tokens). Rows fetched later replace earlier ones for the
same (date, model_permaslug), so OpenRouter's revisions to recent days are picked up.

Usage:
  python usage.py              # the last 7 complete days (the daily workflow runs this)
  python usage.py --backfill   # everything since 2025-01-01, in 30-day windows
  python usage.py --start 2026-01-01 --end 2026-03-31

Data licence: CC BY 4.0. When you publish anything from it, cite
"Source: OpenRouter (openrouter.ai/rankings), as of <as_of>".
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import requests

BASE = "https://openrouter.ai/api/v1"
DATA_DIR = Path(__file__).parent / "data"
USAGE_CSV = DATA_DIR / "usage" / "rankings_daily.csv"
META_JSON = DATA_DIR / "usage" / "rankings_daily_meta.json"
DATASET_START = dt.date(2025, 1, 1)
WINDOW_DAYS = 30
# The API allows 30 requests/minute per key; stay well under it.
PAUSE_SECONDS = 3


def get(path: str, params: dict, key: str, retries: int = 4) -> dict:
    headers = {
        "Authorization": f"Bearer {key}",
        "User-Agent": "openrouter-catalogue-analysis/0.1",
    }
    for attempt in range(retries):
        r = requests.get(f"{BASE}/{path}", params=params, headers=headers, timeout=60)
        if r.status_code == 429 or r.status_code >= 500:
            if attempt == retries - 1:
                r.raise_for_status()
            time.sleep(int(r.headers.get("Retry-After", 0)) or 2 ** (attempt + 2))
            continue
        if not r.ok:
            raise SystemExit(f"{r.status_code} from {path} {params}: {r.text[:500]}")
        return r.json()
    raise AssertionError("unreachable")


def windows(start: dt.date, end: dt.date):
    """Split [start, end] (inclusive) into windows of at most WINDOW_DAYS days."""
    while start <= end:
        stop = min(start + dt.timedelta(days=WINDOW_DAYS - 1), end)
        yield start, stop
        start = stop + dt.timedelta(days=1)


def load_existing() -> dict[tuple[str, str], int]:
    if not USAGE_CSV.exists():
        return {}
    with USAGE_CSV.open(newline="") as f:
        return {(r["date"], r["model_permaslug"]): int(r["total_tokens"]) for r in csv.DictReader(f)}


def save(rows: dict[tuple[str, str], int]) -> None:
    USAGE_CSV.parent.mkdir(parents=True, exist_ok=True)

    def order(item):
        (date, slug), tokens = item
        # Same order as the API: by date, then tokens descending, with `other` last.
        return (date, slug == "other", -tokens, slug)

    with USAGE_CSV.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["date", "model_permaslug", "total_tokens"])
        for (date, slug), tokens in sorted(rows.items(), key=order):
            w.writerow([date, slug, tokens])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backfill", action="store_true", help=f"fetch everything since {DATASET_START}")
    ap.add_argument("--start", type=dt.date.fromisoformat, help="first day (YYYY-MM-DD, UTC)")
    ap.add_argument("--end", type=dt.date.fromisoformat, help="last day (default: yesterday, UTC)")
    ap.add_argument("--days", type=int, default=7, help="days to fetch when --start is not given (default 7)")
    args = ap.parse_args()

    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        sys.exit("OPENROUTER_API_KEY is not set. Create a key at openrouter.ai/settings/keys.")

    end = args.end or (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1))
    if args.backfill:
        start = DATASET_START
    else:
        start = args.start or end - dt.timedelta(days=args.days - 1)
    start = max(start, DATASET_START)

    rows = load_existing()
    before = len(rows)
    meta = None
    for i, (a, b) in enumerate(windows(start, end)):
        if i:
            time.sleep(PAUSE_SECONDS)
        resp = get("datasets/rankings-daily", {"start_date": a.isoformat(), "end_date": b.isoformat()}, key)
        meta = resp.get("meta", {})
        fetched = {(r["date"], r["model_permaslug"]): int(r["total_tokens"]) for r in resp["data"]}
        # Replace whole days, so a model that dropped out of a revised top 50 doesn't linger.
        days = {d for d, _ in fetched}
        rows = {k: v for k, v in rows.items() if k[0] not in days}
        rows.update(fetched)
        print(f"{a} to {b}: {len(fetched)} rows over {len(days)} days (as of {meta.get('as_of')})")

    save(rows)
    if meta:
        META_JSON.write_text(json.dumps(meta, indent=2) + "\n")
    print(f"{USAGE_CSV}: {len(rows)} rows ({len(rows) - before:+d})")


if __name__ == "__main__":
    main()
