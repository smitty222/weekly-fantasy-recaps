"""Saves each recap and emails the preview address.

Only "preview" delivery exists in this version: the recap goes to the single address in
the RECAP_PREVIEW_TO secret, and nothing reaches the league.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from .config import League

OUT_DIR = Path(__file__).resolve().parent.parent / "out"
QUEUE_DIR = OUT_DIR / "queue"


def save(league: League, week: int, result: dict, facts: dict) -> Path:
    folder = OUT_DIR / league.slug
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"week-{week:02d}.md"
    path.write_text(result["text"] + "\n")
    (folder / f"week-{week:02d}.facts.json").write_text(json.dumps(facts, indent=2))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as fh:
            fh.write(f"## {league.name}, Week {week} ({result['source']})\n\n")
            for w in result["warnings"]:
                fh.write(f"> {w}\n\n")
            fh.write("```\n" + result["text"] + "\n```\n\n")
    return path


def save_html(league: League, week: int, html: str) -> Path:
    folder = OUT_DIR / league.slug
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"week-{week:02d}.html"
    path.write_text(html)
    return path


def email_preview(league: League, week: int, result: dict, html: str | None = None) -> str:
    """Sends through Resend. Returns a short status line; never raises."""
    if league.delivery_mode != "preview":
        return f"skipped: delivery mode '{league.delivery_mode}' isn't supported yet"
    raw_key = os.environ.get("RESEND_API_KEY") or ""
    raw_to = os.environ.get("RECAP_PREVIEW_TO") or ""
    # Secrets pasted on a phone often pick up a space or a line break, which Resend refuses.
    key, to = raw_key.strip(), raw_to.strip().strip("<>").strip()
    if not key or not to:
        return "skipped: RESEND_API_KEY or RECAP_PREVIEW_TO isn't set"
    if (key, to) != (raw_key, raw_to):
        print("::warning::trimmed extra spaces or line breaks from the saved key or address")
    # Phone keyboards capitalize the first letter. Email addresses aren't case-sensitive,
    # but Resend's test sender only mails the account's own address and compares it exactly.
    to = to.lower()
    if not key.startswith("re_"):
        print("::warning::the saved Resend key doesn't start with re_, so it may be incomplete")
    sender = os.environ.get("RECAP_FROM", "Fantasy Recaps <onboarding@resend.dev>")
    body = result["text"]
    if result["warnings"]:
        body = "\n".join(f"NOTE: {w}" for w in result["warnings"]) + "\n\n" + body
    payload = {
        "from": sender,
        "to": [to],
        "subject": f"{league.name} \u00b7 Week {week} Recap",
        "text": body,
    }
    if html:
        payload["html"] = html
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "fantasy-recaps/0.1"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return f"emailed preview (HTTP {resp.status})"
    except urllib.error.HTTPError as exc:  # report, don't crash the other leagues
        # Only the status and Resend's error type: the message can hold an address,
        # and this line shows in a public repository's run notes.
        kind = ""
        try:
            kind = str(json.loads(exc.read().decode() or "{}").get("name", ""))[:40]
        except Exception:
            pass
        return f"email failed: HTTP {exc.code}" + (f" ({kind})" if kind else "")
    except Exception as exc:
        return f"email failed: {type(exc).__name__}"


def queue_email(league: League, week: int, result: dict, html: str | None = None,
                web_url: str | None = None) -> str:
    """Saves the email to send after the web page is live (python -m recap.send_queued)."""
    QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    item = {"league": league.slug, "week": week, "result": result, "html": html, "web_url": web_url}
    (QUEUE_DIR / f"{league.slug}-week-{week:02d}.json").write_text(json.dumps(item))
    return "email queued until the web page is live"
