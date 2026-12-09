# Vaynakh Dictionary

Chechen (**Noxçiy Abat** Latin + English) dictionary backend, responsive Web UI, and Discord bot powered by a **167,800+ entry** lexicon.

## Features

- **Web Dictionary UI (`GET /`)**: Instant search with language filters, diacritic-tolerant ASCII matching (`qamel` finds `q̇amel`), Word of the Day, Random entry, Category browser, light/dark mode, and a live Noxçiy Abat transliterator.
- **Fast SQLite REST API**: Indexed search across Chechen Latin, English, and source scripts, deterministic `/word-of-day`, `/categories`, `/category/<name>`, `/random`, `/stats`, `/transliterate`, and `/health`.
- **Automatic Dataset Bootstrap**: Because the full dataset is >100 MB uncompressed, `app.py` automatically downloads the compressed `words_latin.json.gz` (~23 MB) from the [`v1.0-dataset`](https://github.com/Orstkhoy/Vaynakh-Dictionary/releases/tag/v1.0-dataset) GitHub Release on first run and imports it into SQLite.
- **Discord Bot (`NoxchoDictionaryBot.py`)**: Slash commands (`/chechen`, `/random`, `/word_of_day`, `/categories`, `/category`, `/transliterate`, `/pronunciation`, `/batch_search`, `/quiz`, `/quiz_mc`, `/answer`, `/my_stats`, `/statistics`) with paginated results and opt-in logging.

## Quick Start (Local)

```bash
pip install -r requirements.txt
python app.py
```

Open `http://localhost:27016` in your browser for the Web UI, or hit `http://localhost:27016/api` for JSON endpoint info.

> On first launch, `app.py` downloads `words_latin.json.gz` from the GitHub Release (unless a `words*.json` / `words*.json.gz` file is already in the folder) and builds `chechen_dictionary.db`.

### Running the Discord Bot

1. Copy `.env.example` to `.env` and set `DISCORD_TOKEN` (and `API_URL` if hosted remotely).
2. Run:

```bash
python NoxchoDictionaryBot.py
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

1. Create a new **Web Service** on Render pointing to this repo with **Docker** runtime (or Python runtime with build `pip install -r requirements.txt` and start `gunicorn --preload --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 180 wsgi:app`).
2. Render automatically injects `PORT`. On first boot, the app downloads `words_latin.json.gz` from GitHub Releases and initializes SQLite.
3. Optional: attach a custom subdomain (for example `dict.bazaev.de`) via Cloudflare CNAME.
