# Release layout

**As published from version 0.1.0 (2026-11-24), with the easy-access files from 0.2.0
(2026-11-30), and the yearly CSV files and weekly versions from 0.2.1.** The dataset goes to Hugging Face
(`obadakr/newsattention`), with a Kaggle mirror of the same tables; Zenodo keeps the code and
the documents only, through a GitHub release. `newsattention release build` writes a version's
files into `data/release/VERSION/` (never tracked), and `newsattention release check` checks
them.

## On Hugging Face
Each table is one **configuration** with one **split**, `train`, so a user loads one table in
one line:

```python
from datasets import load_dataset

events = load_dataset("obadakr/newsattention", "events", split="train")
```

| Configuration | Files | One row per | License |
|---|---|---|---|
| `events` (default) | `events/YYYY-MM.parquet` | event | **CC BY-SA 4.0**, credited to Wikipedia's contributors with the portal page and revision id of each event |
| `event_pages` | `event_pages/YYYY-MM.parquet` (by the event's month) | event and linked article: item, page id, title, link order, `in_text`, `story_level` | CC0 1.0 |
| `pages` | `pages/pages.parquet` | linked English article (creation estimate, moves) | CC0 1.0 |
| `views_api` | `views_api/YYYY-MM.parquet` | item, language and day (inside a series' fetched days, a day without a row had no views) | CC0 1.0 |
| `series` | `series/series.parquet` | item and language: the first and last day fetched, and whether older titles are joined in | CC0 1.0 |
| `views_dp` | `views_dp/YYYY-MM.parquet` | item, language, country and day, as published by Wikimedia | CC0 1.0 |
| `attention` | `attention/YYYY-MM.parquet` (by the event's month) | event, item, language and day 0 to 28 | CC0 1.0 |
| `attention_summary` | `attention_summary/YYYY-MM.parquet` | event, item and language: the measures | CC0 1.0 |
| `country_status` | `country_status/YYYY-MM.parquet` | event, item, language and country | CC0 1.0 |

Next to the tables: `README.md` (the card), `LICENSES.md` (the license of each table and column)
and `manifest.json` (every file's rows, size and SHA-256, its rows hash and the version that
last changed it, each table's license, and the first and last day each source was read). Every
Parquet file also names its table, license and the version that wrote it in its own metadata,
and the event files carry the credit line.

**Why this layout.**
- **One configuration per table** because the tables have different columns; a configuration
  is how the Hub keeps them apart and how `load_dataset` names them. `events` is the default:
  it is small and it is where a reader starts.
- **One split, `train`**, because the tables are not split for training or testing; `train` is
  the Hub's name for a single split, so every tool that expects a split finds one.
- **Monthly files** (shards) for the large tables (`views_api`, `views_dp`, `attention`, and the
  others for the same reason): each file is a few megabytes, the viewer reads one file at a
  time, a user can load one month with `data_files`, and an update changes only the newest
  months, so a new version uploads a few files rather than the whole table.
- `pages` and `series` are one file each, in their own folders, so every configuration reads
  `TABLE/*.parquet`.

Views and measures are keyed by the Wikidata item (`qid`) and the language edition. A linked
English article with no Wikidata item has its English views under its `page_id`, with an empty
`qid`, in `views_api`, `series`, `attention` and `attention_summary` (in `views_dp`, `page_id`
is the page of the published row). Once such an article has an item, its views are under the
item instead. This layout was accepted on 2026-11-23.

**Left out.** The roles (`role`, `role_confidence`) are computed in the local tables but do not
ship (see the [method](method.md), section 4); `release check` fails on either column. Rows
named in `data/removals.csv` are left out of every table (see
[corrections and removals](corrections.md)).

## The easy-access files (from 0.2.0)
Beside the Parquet files, for readers who do not use Parquet; the card's configurations still
read the Parquet files only, and the manifest lists these files apart (`access_files`):

| File | What it holds | License |
|---|---|---|
| `00_start_here_events.csv` | one row per event: the `events` columns, the address of the revision read, and per-event summaries from existing measures (links, linked items, English links; the highest day-0 and day-1 lift over the English links with that link's order, peak day and half-life; the most countries on day 0 and languages with a lift of 2) | CC BY-SA 4.0 as a whole |
| `00_start_here_events.xlsx` | the same rows, with a Read me sheet and a Fields sheet | CC BY-SA 4.0 |
| `codebook.csv` | every column of every table and of the start-here file: type, meaning, allowed values, license | CC0 1.0 |
| `csv/<table>/<table>-YYYY.csv.gz` | from 0.2.1: one gzipped CSV file per year of the event's date, for `events`, `event_pages`, `attention`, `attention_summary` and `country_status` | the table's |
| `csv/pages.csv.gz`, `csv/series.csv.gz` | one gzipped CSV file each | CC0 1.0 |

`views_api` and `views_dp` are Parquet only: they are keyed by the day of the views, and each
passed 500 MB as one gzipped CSV file (0.2.0 measured it). Version 0.2.0 had one gzipped CSV
file per table, `csv/<table>.csv.gz`; 0.2.1 replaced them with the files above.

**The same rows give the same bytes.** The CSV rows are sorted (`events` by date, a day's events
in the portal's order; `event_pages` by event and link order; the measure tables by event date
and event; `pages` by page id; `series` by item, page id and language), gzip runs at a fixed level
and its header holds no time, and a file whose content did not change is carried over from the
previous version byte for byte. A weekly version therefore replaces only the current year's CSV
files (and, early in January, the previous year's).

In the CSV files and the workbook, yes and no are 1 and 0, a list's items are joined with "; ",
dates are YYYY-MM-DD and times are UTC. `release check` fails when one of these files is missing,
and regenerates each from the Parquet files to compare it by SHA-256.

## On Kaggle
The Kaggle command line uploads the files of one folder and skips subfolders, so the mirror
holds the same tables as **one Parquet file per table** (`events.parquet` and so on), with the
same `LICENSES.md`, a manifest of its own files, `dataset-metadata.json` and a cover drawn by
code (`newsattention release kaggle`). From 0.2.0 it also holds the start-here files, the
codebook and a plain `<table>.csv` file of each table up to 500 MB (from 0.2.1 the yearly files
joined, with the header once; Kaggle unpacks a gzipped file on upload); no `README.md`. Kaggle shows one license per dataset: the mirror shows
CC BY-SA 4.0, the one license that is true of every file (CC0 material may be shared under it),
and `LICENSES.md` gives each table's own license.

## Updates
A new version comes each week (see [automation](automation.md)): on Mondays a job on the
maintainer's computer builds and checks the next version and opens a draft pull request on the
dataset, which the maintainer merges. Minor versions (0.1.0, 0.2.0, 0.3.0) are tagged on Hugging
Face and archived on Zenodo; the weekly versions (0.2.1 to 0.2.3, then 0.3.1 and on) are not
tagged, and each is
pinned by its commit (titled with its version and pull request in the dataset's history, such
as "NewsAttention 0.2.1 (#2)").

A version that corrects released values says so: its card and every later card list the
correction, and its `manifest.json` names it under `corrections` (the version, what was wrong,
the versions that held it, what changed). See [corrections](corrections.md).

From 0.2.1 a version carries over byte for byte every file whose rows did not change since the
version before (compared by a hash of the rows, `rows_sha256`, never of the bytes); such a file
keeps naming the version that wrote it, and `manifest.json` gives it as `changed_in`. A weekly
pull request therefore holds the files that changed: the newest months of the event tables
(new events, re-reads at 7 and 30 days, follow-up views), the months of `views_api` that a newly
linked article's earlier views reach, `series` and `pages`, the current year's CSV files, the
start-here files, and the card, `LICENSES.md` and the manifest. English views of an event are
fetched again the day after it and at 7 and 28 days, other languages once more at its day 27,
so other-language measures of an event are complete 28 days after it.
