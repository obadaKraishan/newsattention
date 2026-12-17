# Data card

The card that ships with each version (`README.md` on Hugging Face) is built by
`newsattention release build` from [`src/newsattention/dataset_card.md`](../src/newsattention/dataset_card.md),
with that version's numbers. This page keeps the same facts for the repository, with the build
behind release 0.3.0, **published on 2026-12-17** (release 0.2.0 on 2026-11-30, the first
release, 0.1.0, on 2026-11-24; the weekly versions 0.2.1 to 0.2.3 between them). A new version
follows each week (see [automation](automation.md)). The paper's figures, each with where it
comes from, are in [paper facts](paper-facts.md).

## Summary
NewsAttention links each day's news events, as listed on English Wikipedia's Current Events
Portal, to the daily page views of the Wikipedia articles each event links to: by language
edition (exact counts, Wikimedia Analytics API) and by country (Wikimedia's published,
privacy-protected counts, used as published). Derived tables give, for each event and article,
a baseline before the event, the lift over it, excess views, the peak day, a half-life and
breadth.

- **Curated by:** Obada Kraishan (College of Media and Communication, Texas Tech University)
- **Funded by:** no external funding
- **Languages:** event text in English; page views in every Wikipedia language edition fetched
- **License:** counts, links and measures CC0 1.0; event text CC BY-SA 4.0 with credit
  ([licenses](licenses.md); every version carries a `LICENSES.md` per table and column)
- **Repository:** <https://github.com/obadaKraishan/newsattention>
- **Dataset:** <https://huggingface.co/datasets/obadakr/newsattention> (tags `v0.3.0`, `v0.2.0`
  and `v0.1.0`; the weekly versions are not tagged, and each is pinned by its commit),
  with a mirror of the same tables on Kaggle, updated monthly:
  <https://www.kaggle.com/datasets/obadakraishan/newsattention>
- **Code and documents (no data table):** Zenodo, DOI 10.5281/zenodo.24487868 (all versions;
  release 0.3.0: 10.5281/zenodo.25333465; release 0.2.0: 10.5281/zenodo.24691490; release
  0.1.0: 10.5281/zenodo.24487869)

## Uses
- **Intended:** research on public attention to news: how long attention to an event lasts,
  where it travels across countries and languages, which events get little or none, and how
  attention differs by event category and by the news sites the portal cites.
- **Out of scope:** anything about individual readers; attempts to remove the privacy noise or
  to estimate unpublished countries; treating page views as all public attention; ranking
  countries or peoples by "interest" without the caveats below.

## Structure
Each table is one configuration on Hugging Face, stored as Parquet files (one per month for
the large tables); see the [release layout](release-layout.md).

| Table | One row per | Source |
|---|---|---|
| `events` | event on a portal day page | Current Events Portal (CC BY-SA 4.0 text) |
| `event_pages` | link from an event to an article: item, page id, title, link order, `in_text`, `story_level` | portal links, resolved through the Wikipedia API |
| `pages` | linked English article: creation estimate, moves in the span | MediaWiki API (page ids, first revisions, move log) |
| `views_api` | item, language and day (inside a series' fetched days, a day without a row had no views); an English article with no Wikidata item is named by its `page_id`, with an empty `qid` | Analytics API, exact |
| `series` | item and language: first and last day fetched, and whether older titles are joined in | derived |
| `views_dp` | item, language, country and day, as published | differentially private files, noisy |
| `attention` | event, item, language and day 0 to 28 | derived |
| `attention_summary` | event, item and language: the measures | derived |
| `country_status` | event, item, language and country | derived from `views_dp` |

**The easy-access files** (from 0.2.0), beside the Parquet files, which stay the full release and
the only files the card's configurations read: `00_start_here_events.csv` and
`00_start_here_events.xlsx` (one row per event, with per-event summaries of its links and of the
attention its English articles got; CC BY-SA 4.0 as a whole), `codebook.csv` (every column of
every table, with its type, meaning, allowed values and license) and gzipped CSV files in
`csv/`: from 0.2.1 one file per table and year of the event's date for `events`, `event_pages`,
`attention`, `attention_summary` and `country_status` (`csv/<table>/<table>-YYYY.csv.gz`), and
one file each for `pages` and `series` (0.2.0 had one file per table). `views_api` and
`views_dp` stay Parquet only. `release check` regenerates each of them from the Parquet files
and compares it by SHA-256.

Field definitions are in `codebook.csv` and in `src/newsattention/schema.py`;
`newsattention validate FILE` checks a file against the schema. The roles of the links (`role`, `role_confidence`) are computed in the local
tables but are **not released** (see below).

## Creation
- **Events:** each portal day page is read as wikitext through the MediaWiki API, with its
  revision id, and parsed into headings, events, story headings, links and cited news domains.
  Each day is read again after 7 and after 30 days; each re-read replaces the earlier one.
- **Links:** titles are resolved after redirects to page ids and Wikidata ids.
- **Views:** Analytics API per-article daily views (`all-access`, human `user` agent); the
  daily differentially private file by country, project and page, filtered to the linked items.
- **Measures:** see the [method](method.md).
- **Provenance:** every row is computed by code from the sources; no row is written or edited
  by hand, and no row is produced or labeled by a language model.

## Size
Version 0.3.0 as built on 2026-12-17 (portal days 2023-02-06 to 2026-12-13, views from
2023-01-09 to 2026-12-13; the sources read from 2026-11-13 to 2026-12-16):

- 1,407 portal day pages, **22,337 events**, linked to **34,130 Wikidata items** and 2 English
  articles with no item; 5,073 linked English articles moved inside the span, and each of their
  English series is joined across its titles.
- Language views: 113,728 series in 198 language editions (English and up to five others per
  item); country views: the published rows of the linked items in 242 countries.
- `country_status`: `not_published` 38.4%, `tracked` 26.3%, `appeared` 17.4%, `unclear` 17.1%,
  `insufficient_files` 0.8%.

| Table | Files | Rows | Size (Parquet, zstd) | License |
|---|---:|---:|---:|---|
| `events` | 47 | 22,337 | 2.5 MB | CC BY-SA 4.0 |
| `event_pages` | 47 | 132,049 | 2.5 MB | CC0 1.0 |
| `pages` | 1 | 34,132 | 1.0 MB | CC0 1.0 |
| `views_api` | 48 | 142,582,802 | 238.0 MB | CC0 1.0 |
| `series` | 1 | 113,728 | 0.4 MB | CC0 1.0 |
| `views_dp` | 47 | 59,181,053 | 358.1 MB | CC0 1.0 |
| `attention` | 47 | 17,429,310 | 112.2 MB | CC0 1.0 |
| `attention_summary` | 47 | 609,725 | 18.1 MB | CC0 1.0 |
| `country_status` | 47 | 4,002,716 | 23.2 MB | CC0 1.0 |
| **all** | **332** | **224,107,852** | **756.0 MB** | |

The easy-access files add 295.0 MB in 25 files (the start-here CSV file 10.8 MB, its workbook
5.0 MB, and the gzipped CSV files of seven tables, `attention`'s four yearly files the largest at
210.2 MB). The sources behind the version are about 33.2 GB: 32.7 GB of country files, 0.33 GB
of Analytics API answers kept as Parquet, 0.14 GB of move log and 13 MB of portal pages.

**What a weekly version changes.** Version 0.2.1 kept 268 of the 325 Parquet files of 0.2.0
byte for byte (their rows did not change) and replaced 57: all 47 of `views_api` (a newly linked
article's views are read over the whole span), the newest months of the other tables, `pages`
and `series`. With the yearly CSV files, which were new, its pull request held 84 files (539 MB)
of 353 (1,043 MB); version 0.2.3's held 77 files (359 MB) of 360. Release 0.3.0 corrects views in
almost every month, so it replaced 152 of 360 files (613 MB).

## Corrections
Version 0.3.0 corrects two things that every earlier version (0.1.0 to 0.2.3) held, both in the
views by language edition and the measures made from them. Use 0.3.0 or a later version; the
earlier ones are kept to reproduce past work.

- **Wikimedia's re-run of its bot detection, 2026-06-20 to 2026-10-27.** Wikimedia replaced its
  per-article counts for those days in November 2026, while this dataset was first being filled,
  so most series held the older counts from July on. 0.3.0 reads the days again (120,247 calls):
  7,941,046 daily counts change in 112,597 of the 113,728 series, the total over those days
  rises by 0.2%, and 2,030,917 `attention` rows and 85,973 `attention_summary` rows change with
  them, for events from 2026-06-07 to 2026-11-24.
- **Views under an old title counted twice.** In 478 English series, 36,304,090 views on 607 days
  (mostly the day a page moved) were added twice; 0.3.0 counts them once. 3,043 `attention` rows
  and 973 `attention_summary` rows change.

The country counts, the events and the links are not concerned. Version 0.2.2 had already
corrected one day of 0.2.1 (2026-11-30, under "Bias, risks and limits" below); the card names it
too from 0.3.1 on. The log of all three, with the counts files, is in
[corrections](corrections.md), and the
[method](method.md) says what was read again and how ("Days read again").

## Bias, risks and limits
- Page views are reading on Wikipedia, not all public attention; Wikipedia's reach differs by
  country, language and access.
- Country counts are noisy (95% of rows within about 36 views of the true value for lower-risk
  countries) and thresholded (rows below 90, 550 or 1,000 views are not published, by the
  country's risk class); some countries are never published. A missing country row is not zero.
- The portal's events are an editorial selection by volunteers and lean toward
  English-language news. A few events consist of one linked article title rather than a
  sentence.
- Known gaps in the country files: United States rows from 2023-02-06 to 2023-09-19 come from
  Wikimedia's older method (threshold 450), as do every country's rows on seven days of 2023;
  countries of medium and higher risk only from 2024-02-15; single days can be missing or
  empty (the file for 2026-11-08 was empty when read; the file for 2026-11-21 answered 404 on
  2026-11-23 and is in release 0.2.0, read on 2026-11-30; the file for 2026-11-30 was not yet
  published when version 0.2.1 was built, and is in release 0.3.0). Events before 2023-02-27 have too few baseline days with a file for a country
  status (`insufficient_files`).
- **Version 0.2.1 reads 2026-11-30 as a day with no views for 660 series, and its measures
  with it.** It was built before the Analytics API had published 2026-11-30's counts. The
  calls of that run asked up to 2026-11-30, the API answered up to 2026-11-29, and the build
  counted 2026-11-30 as fetched with no views. Every other series stops at 2026-11-29, and no
  `views_api` row is wrong. What it changes in 0.2.1, all within 386 events:
  - `series`: 660 of the 113,253 series (300 English, 360 in other languages) give 2026-11-30
    as their `last_day`.
  - `attention`: the 2,403 rows dated 2026-11-30 show 0 views where the count was not yet known.
  - `attention_summary`: the 2,403 rows of the same event-series pairs (1,078 English, 1,325 in
    other languages) count that day in `observed_days`. In 1,449 of them (715 English, 734 in
    other languages; 339 events) the half-life ends on that zero day: `half_life_days` has a
    value and `half_life_censored` is false, where the half-life was not yet observed. `excess_7`
    of 169 rows (events of 2026-11-23) and `excess_28` of 135 rows (events of 2026-11-02) count
    the day as 0 views. For the events of 2026-11-30, 51 rows give `views_day0`, `peak_day` and
    `peak_views` as 0, and 46 of them `lift_day0` as 0; for the events of 2026-11-29, 100 rows
    give `lift_day1` as 0. Their `baseline`, `countries_day0` and `languages_lift2` are right.
  - The start-here files (`00_start_here_events.csv` and `.xlsx`): 62 of the 22,152 events.
    54 give a half-life that ends on the zero day (`max_lift_day0_half_life_days` 48 events,
    `max_lift_day1_half_life_days` 40); 8 events of 2026-11-30 give `max_lift_day0` as 0 and 11
    events of 2026-11-29 give `max_lift_day1` as 0, each with its link order and peak day.
    Their other columns are right.
  - The gzipped CSV files of 2026 (`csv/attention/attention-2026.csv.gz` and
    `csv/attention_summary/attention_summary-2026.csv.gz`) hold the same rows.

  Since then the update records such calls, treats those days as not fetched and asks for them
  again (see [automation](automation.md)). Version 0.2.2 read 2026-11-30 again for 653 of the 660
  series (644 of them had views) and ends the other 7 before it, and its measures follow.
- **When an event's measures are complete.** English views are fetched again the day after
  an event and at 7 and 28 days, so its English measures are current from the next day. Other
  languages are fetched once more, at the event's day 27, so **other-language measures of an
  event are complete 28 days after it**; until then they stop at the last day fetched (see
  `series`).
- Moved pages: English series are joined across the page's titles at the move dates, and an
  old title that now redirects to the same page adds its views after the move. Views through
  an old title that became another article are left out, and moves in other language editions
  are not followed.
- **Roles left out.** Which link is the event's own article and which the larger story came
  from a rule (no model), checked by hand on a weighted sample of 150 events. It was right for
  82.2% of events on the event's own article, below answering "none" every time (86.4%), and
  for 71.2% on the larger story (against 50.5%); see the [method](method.md), section 4. So the
  first release has no role columns; `in_text`, `story_level`, the creation estimate and the
  moves stay in for users to apply. A second pass of the same reader over 30 of the events
  agreed with the first on 90% of them for the event's own article (Krippendorff's alpha 0.79)
  and on 83% for the larger story (alpha 0.79); see the method, "The recheck, scored once".

## Ethics
See [ethics](ethics.md).

## Citation
The data set's citation is defined once, in `newsattention.citation`; the card's and the Kaggle
description's "How to cite" open with it, and `release check` fails when either does not:

Kraishan, O. (2026). *NewsAttention: Daily news events linked to how many people read about
them on Wikipedia* (Version 0.3.0) [Data set]. Hugging Face.
https://huggingface.co/datasets/obadakr/newsattention

Each version's card gives its own version in the citation. A BibTeX entry follows it, then the Zenodo DOI of the code and documents (no data table),
https://doi.org/10.5281/zenodo.24487868 (all versions; a card built after a release also gives
the release date and that release's DOI), and the credit to Wikipedia's contributors.
`CITATION.cff` gives the dataset as the preferred citation, with the DOIs.

## Contact
The repository's issue forms, for a correction or a removal request; each is answered within
14 days ([corrections and removals](corrections.md)).
