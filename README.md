# OpenRouter catalogue analysis

Explores OpenRouter's public metadata API: which models exist, what they cost, what the free tier offers, and how providers compare on price, quantization, uptime and data retention.

The catalogue endpoints are public and need no key. Token usage per model (`usage.py`) needs an OpenRouter API key; see [Token usage](#token-usage).

## Layout

| File | Purpose |
|---|---|
| `fetch.py` | Downloads a dated snapshot to `data/raw/<YYYY-MM-DD>/` (gzipped JSON, about 300 KB) |
| `usage.py` | Downloads daily token usage per model into `data/usage/rankings_daily.csv` (needs `OPENROUTER_API_KEY`) |
| `tables.py` | Flattens a snapshot into pandas tables (`models`, `endpoints`, `providers`), and loads usage with `load_usage()`. Run it directly to write Parquet files to `data/processed/` |
| `viz.py` | Shared chart styling |
| `notebooks/01_catalogue_free_providers.ipynb` | Analysis: the catalogue, the free models, provider comparisons and token usage |

## Quick start

```bash
pip install -r requirements.txt
python fetch.py            # about 450 requests, ~10-30s
OPENROUTER_API_KEY=... python usage.py   # last 7 days of token usage
jupyter nbconvert --to notebook --execute --inplace notebooks/01_catalogue_free_providers.ipynb
```

The notebook always loads the latest snapshot in `data/raw/`.

## Daily snapshots

`.github/workflows/daily-snapshot.yml` runs every day at 06:17 UTC. It runs `fetch.py` and commits the new snapshot to `data/raw/<date>/` (about 270 KB a day). It then runs `usage.py`, which updates `data/usage/rankings_daily.csv` with the last 7 days of token usage. To run it on demand, go to **Actions → Daily OpenRouter snapshot → Run workflow**. Tick **backfill** there to download all usage since 2025-01-01.

The usage step reads the `OPENROUTER_API_KEY` repository secret. If that step fails, the catalogue snapshot is still committed and the run is marked as failed. The notebook isn't re-run automatically; re-run it whenever you want updated charts.

## Endpoints used

| Endpoint | Contents |
|---|---|
| `GET /api/v1/models` | The catalogue: pricing, context and output limits, input/output types, supported parameters, reasoning settings, Artificial Analysis benchmarks, knowledge cutoff, retirement dates |
| `GET /api/v1/models/{id}/endpoints` | Every provider endpoint for one model: price, quantization, limits, uptime (5m/30m/1d) and status |
| `GET /api/v1/endpoints/zdr` | Endpoints with zero data retention |
| `GET /api/v1/providers` | Provider headquarters, data centres, and links to policies and status pages |
| `GET /api/v1/datasets/rankings-daily` | Daily token totals for the top 50 models, plus an `other` row for the rest (needs a key) |

## Token usage

`data/usage/rankings_daily.csv` has one row per day and model: `date`, `model_permaslug`, `total_tokens` (prompt + completion). Each day has the top 50 models by tokens and one `other` row summing every other model, so the rows add up to all of OpenRouter's public traffic that day. The data starts on 2025-01-01. `rankings_daily_meta.json` records when OpenRouter last updated it (`as_of`).

```python
from tables import load_tables, load_usage
usage = load_usage(load_tables().models)   # adds share of the day's tokens and the catalogue model_id
```

- Models outside the daily top 50 are only counted inside `other`.
- Usage uses dated permaslugs (`z-ai/glm-5.4-20261202`). `load_usage` maps them to catalogue ids through each model's `canonical_slug`. Retired models are no longer in the catalogue, so their `model_id` is blank.
- Each provider counts tokens with its own tokenizer, so token counts from different providers don't measure exactly the same thing.
- Each run re-downloads the last 7 days, so OpenRouter's revisions to recent days are picked up.
- The API allows 30 requests a minute and 500 a day. A daily run makes 1 request; a backfill makes about 25.
- Licence: CC BY 4.0. Anything published from it must cite "Source: OpenRouter (openrouter.ai/rankings), as of <as_of>".

## Caveats

- Each snapshot records a single moment. The daily workflow builds the history needed to track price changes and how long free models last.
- `latency_last_30m` and `throughput_last_30m` are blank in the public responses.
- `created` is when a model was added to OpenRouter, not its original release date.
- "Open weights" means the listing has a Hugging Face link, which is a proxy.
