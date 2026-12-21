# Vaynakh Dictionary

Chechen (**Noxçiy Abat** Latin + English) dictionary backend, responsive Web UI, and Discord bot powered by an **88,100+ entry** curated, POS-tagged lexicon.

## Project Structure

```text
Vaynakh-Dictionary/
├── vaynakh/                  # Core Python package
│   ├── config.py             # Centralized environment & dataset settings
│   ├── transliteration.py    # Noxçiy Abat Cyrillic -> Latin & ASCII fallback
│   ├── dataset.py            # Dataset discovery, download, and entry normalization
│   ├── db.py                 # SQLite repository, schema migration, FTS5 trigram search
│   ├── api/                  # Flask application factory & REST/UI routes
│   │   ├── __init__.py
│   │   └── routes.py
│   └── bot/                  # Modular Discord bot package
│       ├── config.py         # Bot settings, branding, search choices
│       ├── client.py         # Shared aiohttp.ClientSession API client
│       ├── storage.py        # Atomic user stats & opt-in session logging
│       ├── formatting.py     # Embed helpers & quiz grading
│       ├── views.py          # Paginated search result views
│       ├── commands.py       # Slash command registrations
│       └── main.py           # Bot lifecycle & startup runner
├── static/                   # Web Dictionary UI
│   ├── index.html
│   ├── css/styles.css
│   └── js/app.js
├── scripts/                  # Dataset audit, lexicon fetch, & cleanup pipeline
│   ├── audit_dataset.py
│   ├── fetch_lexicons.py
│   └── clean_dataset.py
├── tests/                    # Unit & API integration tests
│   ├── test_api.py
│   ├── test_bot_helpers.py
│   └── test_transliteration.py
├── app.py                    # Local Flask API/UI entrypoint
├── wsgi.py                   # Gunicorn WSGI entrypoint
├── NoxchoDictionaryBot.py    # Discord bot entrypoint
├── Dockerfile
└── requirements.txt
```

## Features

- **Web Dictionary UI (`GET /`)**: Instant search with `AbortController` cancellation, language filters, diacritic-tolerant ASCII matching (`qamel` finds `q̇amel`), Word of the Day, Random entry, Category browser, system-synced light/dark mode, and a live Noxçiy Abat transliterator.
- **Fast SQLite FTS5 REST API**: External-content FTS5 trigram indexing for millisecond substring search across Chechen, Noxçiy Latin, English, and Russian, deterministic `/word-of-day`, O(log N) `/random`, `/categories`, `/category/<name>`, `/stats`, `/transliterate`, and `/health`.
- **Automatic Dataset Bootstrap**: On first run, `vaynakh.dataset` downloads the compressed `words_latin.json.gz` from the [`v2.0-dataset`](https://github.com/Orstkhoy/Vaynakh-Dictionary/releases/tag/v2.0-dataset) GitHub Release and builds `chechen_dictionary.db`.
- **Discord Bot (`NoxchoDictionaryBot.py`)**: Slash commands (`/chechen`, `/random`, `/word_of_day`, `/categories`, `/category`, `/transliterate`, `/pronunciation`, `/batch_search`, `/quiz`, `/quiz_mc`, `/answer`, `/my_stats`, `/statistics`, `/help`) with owner-scoped pagination and opt-in logging.

## Quick Start (Local)

```bash
pip install -r requirements.txt
python app.py
```

Open `http://localhost:27016` in your browser for the Web UI, or hit `http://localhost:27016/api` for JSON endpoint info.

### Running the Discord Bot

1. Copy `.env.example` to `.env` and set `DISCORD_TOKEN` (and `API_URL` if hosted remotely).
2. Run:

```bash
python NoxchoDictionaryBot.py
```

### Running Tests & Dataset Pipeline

```bash
python -m unittest discover -s tests -v
python scripts/audit_dataset.py
python scripts/fetch_lexicons.py
python scripts/clean_dataset.py --apply
```

## API Endpoints

| Method & Path | Description |
| --- | --- |
| `GET /` | Web Dictionary UI (returns JSON API info for non-HTML clients) |
| `GET /api` | API metadata and route map |
| `GET /health` | Health check with total indexed word count |
| `GET /stats` | Dictionary counts and top categories |
| `GET /search?q=lamaz&lang=all&limit=20&offset=0` | Search (`all`, `chechen_latin`, `latin`, `english`, `chechen`, `russian`, `russian_latin`) |
| `GET /word/<id>` | Fetch single entry by ID |
| `GET /random` | Random dictionary entry |
| `GET /word-of-day` | Deterministic daily word (UTC) |
| `GET /categories` | List all categories with counts |
| `GET /category/<name>?limit=20&offset=0` | Paginated entries in a category |
| `GET /transliterate?text=...` | Convert text to Noxçiy Abat Latin + ASCII fallback |
| `POST /reload` | Re-import dataset (requires `ADMIN_TOKEN` env var + `X-Admin-Token` header) |

## Deploying (Render / Docker)

This repository includes a production `Dockerfile` and `wsgi.py` (`gunicorn --preload`).

```bash
gunicorn --preload --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 180 wsgi:app
```
