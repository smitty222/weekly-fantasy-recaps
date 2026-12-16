# Fantasy recaps

Writes a weekly recap for each fantasy football league in `leagues/` and emails it.
It runs on GitHub Actions every Tuesday after Monday Night Football.

This first version only emails a **preview** to one address. Nothing reaches a league yet.

## How it works

1. `recap/sleeper.py` or `recap/mfl.py` reads the finished week from Sleeper or MyFantasyLeague: matchups, starters and bench, player scores, standings. Sleeper needs no key.
2. `recap/storylines.py` finds the storylines with plain code: closest game, blowout, high and low score, top players, worst bench call.
3. `recap/writer.py` has Claude write the recap from those facts, then checks every score in it against the data. A recap with a made-up number gets one rewrite; if it's still wrong, the preview email says so.
4. On Sleeper, `recap/dashboard.py` works out the week's dashboard from every week so far: the playoff race and cut line, each game's best possible lineup and bench points, luck (each team's record against everyone), power rankings, season records set that week, pickups that paid off and next week's games. `recap/render.py` lays it out as an HTML email in The League 2026's scoreboard look. All of it is plain arithmetic, so it's free.
5. `recap/deliver.py` saves the recap and the dashboard (`out/<league>/week-NN.html`) and emails the preview. The email shows the dashboard, with the plain recap as its text version. With a Claude key, Claude's write-up goes at the top as "The story".

Without a Claude API key it writes a plain, free summary instead, which is handy for checking the data.

## Adding a league

Copy `leagues/the-league.toml` (Sleeper) or `leagues/drafting-under-the-influence.toml` (MyFantasyLeague), change the name, the league ID (or, on Sleeper, the commissioner's username), dates and style, and commit it. A league with no ID yet is skipped.

### League colors

Each league file can pick its colors with a `[colors]` table: `preset = "turf"` (green and
orange, the default), `"midnight"` (navy and gold), `"taproom"` (burgundy and amber) or `"mfl"` (the navy and
red of MyFantasyLeague's own site), and
any single color can be changed too, such as `hot = "#ff6a13"` for the accent. The presets
and every color they set are in `recap/theme.py`. The email, web pages and share pictures
all use them.

## Settings (GitHub repo > Settings > Secrets and variables > Actions)

| Secret | What it is | Needed? |
|---|---|---|
| `ANTHROPIC_API_KEY` | Claude API key from console.anthropic.com (prepaid credit, about 5 cents a recap) | For the Claude-written recap |
| `RESEND_API_KEY` | Resend API key (free tier) | For email |
| `RECAP_PREVIEW_TO` | The one address that gets preview emails | For email |
| `MFL_APIKEY_DUTI` | The commissioner's read-only MFL API key | Only if the league's data isn't public |

Resend's test sender only delivers to the address on your own Resend account, so use that address for `RECAP_PREVIEW_TO` until a domain is set up.

## Running it

- **Automatically:** Tuesdays at 12:00 UTC (7 AM Eastern), once this is on `main`.
- **By hand:** Actions > Weekly recap > Run workflow, with an optional league and week.
- **On every pull request:** the Dry run workflow writes a free plain recap of the week that just ended, with no email.
- **Locally:** `pip install -r requirements.txt`, then `python -m recap --week 14 --no-email`.
  `python -m recap --fixture tests/fixtures/sample_week.json --week 14 --no-email` runs on made-up sample data.

## Tests

`python -m unittest -v`

## Not built yet

- Posting to the MFL message board (needs a stored owner login, and the commissioner's OK)
- Emailing the whole league, other platforms (ESPN, Yahoo), the sign-up page

## League history

For Sleeper leagues, each recap also walks back through every earlier season Sleeper links
to the league (`previous_league_id`) and compares this week with all of it: all-time
records (new ones go at the top of the email, with the record they broke), where this
week's high and low scores rank in league history, all-time head-to-head series, scoring
pace against the same week of past seasons, career standings and champions. Only
regular-season games count. If the history can't be loaded, the recap still goes out
without it.

Seasons from before a league moved to Sleeper (from ESPN, say) live in
`data/<league>/`, taken from the league's own record sheet:

- `seasons.csv`: one row per team per season (finish, record, points for and against,
  and whether that seat's manager then is still its manager).
- `league.json`: one entry per seat (a spot in the league that keeps its history across
  managers), with the names it uses on Sleeper and its best and worst single week.

With those, the recap adds the all-time high and low score, a team's best or worst week
in its history, season records for points and wins (with who's on pace for one), careers
and champions back to the first season. Close calls show too, like a score just short of
the all-time low. The sheet has no game-by-game scores, so blowouts, close games and
head-to-head series start from the first Sleeper season. To add a season, add its rows to
`seasons.csv`; a run prints a warning if a Sleeper team can't be matched to a seat.

## Web pages

Each week's dashboard is also published as a web page, so it reads well on a phone.

- The weekly run writes `site/<league>/week-NN.html` and a list of weeks at `site/<league>/index.html`, then commits `site/` back to the repo.
- Vercel (the free plan, project "fantasy-recaps", root directory `site`) deploys `main` to https://fantasy-recaps-xi.vercel.app.
- The email waits until the page answers, then goes out with a "View on the web" link at the top.
- Anyone with a link can open a page. Pages are marked noindex, so search engines skip them.
