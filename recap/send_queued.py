"""Sends the emails that python -m recap --queue-email held back.

Runs after the workflow has pushed the new pages, and waits (up to a few minutes) for
each recap's web page to answer before emailing, so the "View on the web" link works
the moment the email lands. If the page is still not up, the email goes anyway.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

from .config import load_leagues
from .deliver import QUEUE_DIR, email_preview

WAIT_SECONDS = 240


def page_is_up(url: str) -> bool:
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "fantasy-recaps/0.1"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except Exception:
        return False


def wait_for(url: str, wait: float = WAIT_SECONDS, step: float = 10) -> bool:
    deadline = time.monotonic() + wait
    while True:
        if page_is_up(url):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(step)


def main() -> int:
    if not QUEUE_DIR.exists():
        print("no queued emails")
        return 0
    leagues = {lg.slug: lg for lg in load_leagues()}
    failures = 0
    for path in sorted(QUEUE_DIR.glob("*.json")):
        item = json.loads(path.read_text())
        league = leagues.get(item["league"])
        if league is None:
            print(f"{path.name}: league file is gone, skipped")
            continue
        if item.get("web_url") and os.environ.get("RECAP_WAIT_FOR_PAGE", "true") == "true":
            up = wait_for(item["web_url"])
            print(f"{league.slug}: web page {'is up' if up else 'not up yet, emailing anyway'}")
        status = email_preview(league, item["week"], item["result"], item.get("html"))
        print(f"{league.slug}: week {item['week']}: {status}")
        if status.startswith("email failed"):
            failures += 1
            print(f"::error::{league.slug} week {item['week']}: {status}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
