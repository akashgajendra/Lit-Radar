# litradar

A small personal library of arXiv papers that runs on your Mac. Add a paper, read the PDF next
to a summary of it, search everything you've saved, and ask questions about it.

## Features

| Feature | What it does | Cost |
|---|---|---|
| **Add a paper** | Paste an arXiv ID or link. Saves the PDF and makes its full text searchable in a few seconds. | free |
| **Profile** | Edit `profile.md`, your interests, in the browser. Saving re-ranks the library. | free |
| **Library** | Lists your papers, best match to your interests first. | free |
| **PDF viewer** | Shows the whole paper on its page. Page links next to quotes jump to that page. | free |
| **Summary** | A local model writes the takeaway, problem, approach, key results, limitations and why it matters to you. Written once, then saved. | free, ~20 min |
| **How to recreate it** | Part of the summary: data, model, training, evaluation, compute and code, plus what wasn't found and where the paper contradicts itself. | free |
| **Schedule** | Turn the nightly run on or off, and set its start time and number of papers. | free |
| **Search** | Answers your question from your papers in 1 to 2 minutes, using the local model, and links each claim to its passage. The passages show straight away, found by meaning. | free |
| **Ask** | Claude answers a question using only your papers, with quotes. | ~$0.03 |
| **Quote check** | Marks every quote ✓ if it's really in the paper, ✗ if not. | free |
| **Daily papers** | Every night, adds the new arXiv papers (15 by default) that best match your interests, with PDF and full text, and summarises them. Never adds the same paper twice. | free |

### Limits

- **Check recreation details against the PDF.** The local model sometimes mixes up the paper's
  own setup with a competitor's. A ✓ means the quote is real, not that it was read correctly.
- Summaries are started from the terminal; there is no button for it yet.
- Daily papers are picked by similarity to `profile.md` only.
- arXiv only. Answers from Ask aren't saved.

## Setup

You need Docker Desktop, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com).

```sh
cp .env.example .env         # add ANTHROPIC_API_KEY if you want to use `ask`
uv sync
docker compose up -d         # the database
ollama pull qwen3:14b        # writes the summaries, 9 GB
```

## Use

```sh
uv run lit serve                          # web pages on http://localhost:8000
uv run lit add 2306.15006                 # add a paper with its PDF and full text
uv run lit summarize 2306.15006           # write its summary once (~20 minutes)
uv run lit search "how is DNA tokenized"
uv run lit ask "Why did DNABERT-2 drop k-mers?"     # paid
uv run lit ingest                         # fetch abstracts of new papers since last time
uv run lit daily --preview                # list today's best 15 new papers, save nothing
uv run lit daily                          # add them and summarise them (~5 hours)
```

Add `--redo` to `summarize` to replace a saved summary. `uv run lit --help` lists every command.

### Run it every night

Open http://localhost:8000/schedule, tick **Run every night**, and choose the start time and number of
papers. macOS then runs `lit daily` at that time, or when the Mac next wakes. The web app doesn't need to
stay open, but Docker Desktop and Ollama must be running.

The page installs [com.litradar.daily.plist](com.litradar.daily.plist) into `~/Library/LaunchAgents/` with
your choices. It expects this repo in `~/Projects/Lit-Radar`; edit the path in the file if needed.

```sh
tail ~/Library/Logs/litradar.log                          # what it did
```

To wake a sleeping Mac for it, run `sudo pmset repeat wakeorpoweron MTWRFSU 00:00:00` once, with your start
time, and leave it plugged in (`sudo pmset repeat cancel` undoes it).

Each run looks back 5 days, and also summarises any saved paper that has no summary yet. If the Mac was off for longer, run `uv run lit daily --days 14` once.

Files you might want to edit:

- [profile.md](src/litradar/profile.md): your interests. Sets the match score and "why it matters to you".
  Also editable at http://localhost:8000/profile.
- [prompts.py](src/litradar/prompts.py): what the local model is asked for each summary.
- [config.py](src/litradar/config.py): settings. Override any of them in `.env`.

## How it works

```
ADD A PAPER (free)
  arXiv ID ─► arxiv.py ─► download PDF ─► ingest.py: PDF to text ─► chunking.py: ~500-token pieces
                              │                                           │
                              ▼                                           ▼
                           pdfs/                        models.py: each piece becomes 384 numbers
                                                                          │
                                                                          ▼
                                                                  Postgres (db.py)

SUMMARISE (free, slow, once per paper)
  whole paper ─────────────► prompt 1: summary ─────┐
  tables + setup passages ─► prompt 2: recreate it ─┴─► quotes.py checks each quote ─► saved

SEARCH (free)
  your words ─► 384 numbers ─► search.py: closest 8 pieces in Postgres ─► list of passages
                                            └─► best 4 ─► ask.py: local model ─► answer

ASK (paid)
  question ─► search.py: best 8 pieces ─► ask.py: Claude ─► quotes.py checks each quote ─► answer

NEW PAPERS (free)
  lit daily ─► arxiv.py: last 5 days of abstracts ─► drop papers already here
            ─► score against profile.md ─► best 15 go through ADD A PAPER ─► SUMMARISE
```

### The five parts

1. **Setup.** Python 3.13 with uv, Postgres + pgvector in Docker, settings read from `.env`, and
   the database schema.
2. **Adding papers.** Downloads the PDF, extracts its text, splits it into chunks and embeds them
   locally. Also fetches abstracts of new papers and scores them against `profile.md`.
3. **Search and ask.** Search finds passages by meaning, and on the web page the local model answers from
   the best 4, for free. Ask sends the best passages to
   Claude and checks that each quote is in its source.
4. **Summaries.** Two prompts run through Ollama: a summary, and the details needed to recreate the
   work. Quotes are checked against the paper, and the result is saved with it.
5. **Web pages and commands.** The library, the paper page with its PDF viewer, search, and the
   `lit` commands.

### Files

Everything is in `src/litradar/`:

| File | Job |
|---|---|
| `web.py`, `templates/` | The web pages |
| `cli.py` | The `lit` commands |
| `ingest.py`, `chunking.py` | PDF to text to searchable pieces |
| `profile.py`, `profile.md` | Your interests, and scoring papers against them |
| `schedule.py` | The nightly job's on/off, time and number of papers |
| `search.py` | Finds the closest passages |
| `summary.py`, `prompts.py` | Writes and saves summaries |
| `ask.py` | Answers questions, with the local model or Claude |
| `quotes.py` | Checks quotes against the paper |
| `arxiv.py` | Gets paper details and PDFs |
| `models.py` | All AI calls: the local model, Claude, embeddings |
| `db.py`, `schema.sql` | The database and its 5 tables |

PDFs are kept in `pdfs/`, which git ignores.

## Tests

`uv run pytest` runs offline with fake models and never costs anything. The tests are kept on this
machine and aren't committed.
