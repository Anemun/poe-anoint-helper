# PoE Anointment Helper

Small site for Path of Exile amulet anointments: tick the oils you own, get the
list of anointments you can actually craft.

Data comes from the wiki page
[List of passive skill anointments](https://www.poewiki.net/wiki/List_of_passive_skill_anointments).

> Not affiliated with or endorsed by Grinding Gear Games. Unofficial fan
> content, produced under the [GGG fan content policy](https://www.pathofexile.com/legal/fan-content-policy).
> Path of Exile and all related assets are property of Grinding Gear Games.

## How it is put together

The site is static. `docs/` is served by GitHub Pages exactly as it sits in the
repository — no build step, no server, no API. The anointment data is a
committed JSON file, and it changes by way of a commit.

`server/` is a second, optional way to run the same site: a small Flask API that
scrapes the wiki itself and keeps a SQLite cache. The published site does not use
it. It is there so the project can be run locally as a self-contained stack, and
so the scraper has a home.

| Path | What it is |
| --- | --- |
| `docs/` | The published site. One HTML page, one stylesheet, one script. |
| `docs/data/anointments.json` | The dataset the page renders. Also the API container's seed, so there is one copy in the repository rather than two that drift. |
| `docs/data/version.json` | Metadata about the file above — see [Update bot](#update-bot). |
| `docs/img/oils/` | Oil inventory icons, committed because Pages has no build step to fetch them. |
| `scripts/update-data.py` | Regenerates both files in `docs/data/` from the live wiki page. |
| `scripts/fetch-oil-icons.py` | Downloads the oil icons into `docs/img/oils/`. Run by hand when the wiki gains an oil. |
| `server/scraper.py` | Parses the wiki page into anointment records; also asks the MediaWiki API for the page's current revision. |
| `server/db.py` | SQLite storage (one table of anointments, one of oils, one of metadata). |
| `server/app.py` | Flask API + the background thread that refreshes the data. |
| `Dockerfile`, `nginx.conf`, `docker-compose.yml` | The local stack. Not involved in the published site. |
| `LICENSE` | MIT for the code; the wiki-derived data has its own terms. |

## Publishing

GitHub Pages, "Deploy from a branch": branch `main`, folder `/docs`. Nothing else
to configure — a push that touches `docs/` republishes the site.

## Update bot

The wiki page changes a few times a league, so a scheduled scrape is mostly
wasted work. The refresh is driven from outside instead: a bot on any machine
with a deploy key polls cheaply, and only commits when the data really moved.

`docs/data/version.json` is the marker it polls:

```json
{
  "updated_at": "2026-08-10T18:49:36+00:00",
  "source": "https://www.poewiki.net/wiki/List_of_passive_skill_anointments",
  "source_revision": { "page_id": 9825, "revision_id": 1618552, "last_modified": "2026-02-27T01:12:02Z" },
  "counts": { "oils": 14, "anointments": 472 }
}
```

The contract:

1. Read `version.json` from the last commit — over
   `raw.githubusercontent.com`, or from a local clone after a `git pull`.
2. Ask the wiki for the page's current revision:
   `python -c "import scraper, json; print(json.dumps(scraper.page_revision()))"`,
   or the MediaWiki API directly. A few hundred bytes, against roughly a megabyte
   for the page itself.
3. Equal `revision_id` — stop, there is nothing to do.
4. Otherwise run `scripts/update-data.py`. It scrapes, refuses an implausible
   result (see `MIN_ANOINTMENTS` / `MIN_OILS` in that file, plus the floors
   inside `scraper.parse`), and rewrites both files in `docs/data/`.
5. Commit whatever `git status --porcelain docs/data` reports, and push. Pages
   picks the push up on its own.

Two details that make the loop quiet:

* `updated_at` moves only when the oils or the anointments actually change. A
  run against an unchanged page leaves `anointments.json` byte-identical, so
  there is nothing to commit and no empty commit in the history.
* The wiki revision is recorded in `version.json` only, never in
  `anointments.json`. A null edit on the wiki bumps the revision without
  touching a single anointment; that produces a one-line commit to the small
  file, which stops the bot from re-scraping the same page every day.

A push from a deploy key or a PAT triggers GitHub workflows normally, unlike a
push made with the built-in `GITHUB_TOKEN` — worth knowing if a workflow is ever
added here. Note also that GitHub disables *scheduled* workflows in a public
repository after 60 days of inactivity; an external bot has no such problem.

## Running it locally

Just the site, no server — the data is a committed file, so any static server
will do:

```sh
python3 -m http.server -d docs 8080     # http://localhost:8080
```

The full stack, with the API scraping the wiki on its own schedule:

```sh
docker compose up --build               # http://localhost:8080
```

In that setup nginx points `data/anointments.json` at the API instead of the
committed file, so the page shows whatever the API last scraped. If the API is
down, the committed file is served and the page still works.

The API on its own:

```sh
python3 -m venv .venv && .venv/bin/pip install -r server/requirements.txt
DB_PATH=./local.db .venv/bin/python server/app.py      # API on :8000
```

Refreshing the committed data by hand:

```sh
.venv/bin/python scripts/update-data.py
.venv/bin/python scripts/fetch-oil-icons.py     # only when an oil was added
```

## The API

Only for the local stack; the published site never calls it.

* `GET /api/anointments` — everything the page needs:
  `{updated_at, source, oils: [{name, rank}], anointments: [{category, oils[3], notable, stats[]}]}`.
  Served from an in-memory cache with an `ETag`. Same shape as
  `docs/data/anointments.json`, which is why the page does not care which one it
  gets.
* `GET /api/health` — `{ok, anointments, updated_at}`.

`category` is one of `notable`, `exclusive` (Blight anointment-exclusive
passives) or `keystone`.

The API keeps its copy of the wiki data in SQLite. A daemon thread wakes up every
`CHECK_INTERVAL_SECONDS` (default 3600) and re-scrapes when the stored data is
older than `REFRESH_INTERVAL_HOURS` (default 24). A scrape that fails, or that
returns an implausibly small table, is discarded and the previous data stays
live. The database is a bind mount at `./data`; losing it costs one re-scrape.

Environment variables: `DB_PATH`, `SEED_PATH`, `REFRESH_INTERVAL_HOURS`,
`CHECK_INTERVAL_SECONDS`, `DISABLE_REFRESH=1`, and `WIKI_USER_AGENT` — set that
last one to your own contact if you run the scraper yourself.

## Tests

```sh
.venv/bin/python server/tests/test_all.py
```

Covers the parser (against a fixture page), the published data files, the icon
set, the SQLite swap and the API endpoints.

## Licence

The code is [MIT](LICENSE).

The anointment data in `docs/data/anointments.json` and the oil icons in
`docs/img/oils/` come from the [Path of Exile Wiki](https://www.poewiki.net) and
stay under that wiki's licence,
[CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/) — so a
fork may not sell them or use them commercially, and has to keep the
attribution.

Path of Exile is a game by Grinding Gear Games. This project is unofficial fan
content and is not affiliated with, endorsed by or sponsored by GGG.
