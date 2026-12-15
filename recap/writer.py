"""Writes the recap: with Claude when an API key is set, as a plain summary otherwise."""

from __future__ import annotations

import json
import os
import re

from .config import League
from .storylines import allowed_numbers

DECIMAL = re.compile(r"(?<![\d.])\d+\.\d+(?!\d|\.\d)")

SYSTEM = """You write the weekly recap for a fantasy football league. The league reads it \
in their group chat or email, so it should be fun, quick to read and about the people, \
not the stats.

Rules:
- Use only the facts you are given. Never invent a score, player, trade or result.
- Quote any score exactly as given. Don't round, and don't compute new numbers such as \
averages or season totals.
- Cover every matchup at least briefly, plus the storylines worth a laugh.
- Plain text with short paragraphs. No headings, tables or emoji.
- End with the sign-off line you are given."""


def _prompt(league: League, facts: dict, correction: str | None) -> str:
    s = league.style
    parts = [
        f"League: {league.name}",
        f"Tone: {s.tone}",
        f"Length: about {s.length_words} words",
        f"Sign-off: {s.sign_off}",
    ]
    if s.nicknames:
        parts.append(f"Nicknames and running jokes you may use: {json.dumps(s.nicknames)}")
    if s.avoid:
        parts.append(f"Never mention: {', '.join(s.avoid)}")
    parts.append("Facts for this week (JSON):\n" + json.dumps(facts, indent=2))
    if correction:
        parts.append(correction)
    return "\n\n".join(parts)


def unknown_numbers(text: str, facts: dict) -> list[str]:
    allowed = allowed_numbers(facts)
    return [n for n in DECIMAL.findall(text) if n not in allowed]


def plain_recap(league: League, facts: dict) -> str:
    """A no-AI recap, used when no Claude API key is set. Free, and checks the data path."""
    lines = [f"{league.name}: Week {facts['week']} results", ""]
    for m in facts["matchups"]:
        verb = "tied" if m["tie"] else "beat"
        lines.append(f"{m['winner']} {verb} {m['loser']}, {m['winner_score']} to {m['loser_score']}.")
    if facts["high_score"]:
        lines += ["", f"High score: {facts['high_score']['team']} with {facts['high_score']['score']}."]
    if facts["top_players"]:
        p = facts["top_players"][0]
        lines.append(f"Top player: {p['player']} ({p['position']}) scored {p['score']} for {p['team']}.")
    b = facts["worst_bench_call"]
    if b:
        lines.append(f"Worst bench call: {b['team']} sat {b['benched']} ({b['benched_score']}) "
                     f"and started {b['started']} ({b['started_score']}).")
    lines += ["", "Standings:"]
    lines += [f"{i}. {s['team']} {s['record']}" for i, s in enumerate(facts["standings"], 1)]
    lines += ["", league.style.sign_off]
    return "\n".join(lines)


def write_recap(league: League, facts: dict) -> dict:
    """Returns {"text", "source", "warnings"}."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return {"text": plain_recap(league, facts), "source": "plain",
                "warnings": ["No Claude API key is set, so this is the plain version."]}

    import anthropic

    client = anthropic.Anthropic()
    correction = None
    text = ""
    for attempt in range(2):
        response = client.beta.messages.create(
            model=league.model,
            max_tokens=16000,
            system=SYSTEM,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": _prompt(league, facts, correction)}],
        )
        if response.stop_reason == "refusal":
            break
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        bad = unknown_numbers(text, facts)
        if not bad:
            return {"text": text, "source": "claude", "warnings": []}
        correction = (f"Your last draft used numbers that aren't in the facts: {', '.join(bad)}. "
                      "Rewrite it using only the numbers given.")

    if not text:
        return {"text": plain_recap(league, facts), "source": "plain",
                "warnings": ["Claude declined to write this week's recap, so this is the plain version."]}
    bad = ", ".join(unknown_numbers(text, facts))
    return {"text": text, "source": "claude-unchecked",
            "warnings": [f"The recap may have wrong numbers ({bad}). Check it before sharing."]}
