# Paper facts

Every figure the dataset cards (releases 0.1.0 and 0.2.0), the [method](method.md) and the data
paper give, with where it comes from and when. Figures only: no event text and no titles.
Release 0.1.0 is the dataset as published on 2026-11-24 (Hugging Face `obadakr/newsattention`,
tag `v0.1.0`; the card as updated the same day); release 0.2.0, the version the data paper
describes, as published on 2026-11-30 (tag `v0.2.0`). The 0.2.0 sections come first.

**Release 0.3.0 (2026-12-17) corrects the views by language edition** that 0.1.0 and 0.2.0 held
(see [corrections](corrections.md)), so section 5 below is to be read with its figures. The same
computation on release 0.3.0 is in [`paper-facts-0.3.0.json`](paper-facts-0.3.0.json); it also
covers two more weeks of events, through 2026-12-13 (its section 8 counts the update of
2026-12-14 that read those days). Version 0.2.3 holds the same days without the corrections, so
the last two columns show what the corrections alone change:

| English event pages | 0.2.0 | 0.2.3 | 0.3.0 |
|---|---:|---:|---:|
| `lift_day0`, median | 1.2000 | 1.2004 | 1.2013 |
| `lift_day0` of 2 or more | 30.26% | 30.28% | 30.40% |
| `lift_day1`, median | 1.3124 | 1.3125 | 1.3120 |
| `lift_day1` of 2 or more | 34.48% | 34.48% | 34.50% |
| Each event's highest lift, median | 6.81 | 6.82 | 6.84 |
| Half-life, median days where observed | 2 | 2 | 2 |
| Half-life censored, share of pages with a peak | 33.40% | 33.26% | 33.18% |

## Release 0.2.0: how these figures were made
Release 0.2.0 is the version the data paper describes, published on 2026-11-30 (Hugging Face
`obadakr/newsattention`, tag `v0.2.0` on commit `46d6b8b4`; Kaggle version 2; Zenodo DOI
10.5281/zenodo.24691490 for the code and documents). Sections 1 to 6 below are computed by
`newsattention paper-facts --pack data/release/0.2.0` from the release's own files (its
`manifest.json`, built 2026-11-30T16:34:03Z by code 0.2.0.dev0 at `14aa0bc`, and its Parquet
tables), so anyone can compute them again from the published dataset; the full output is
[`paper-facts-0.2.0.json`](paper-facts-0.2.0.json). Percentiles are numpy's default (linear
interpolation). Sections 7 and 8 come from files that are not in the release, and say so.

### 1. Coverage and tables
| Figure | Value |
|---|---|
| Event days | 2023-02-06 to 2026-11-29 (1,393 portal day pages) |
| Daily views | 2023-01-09 to 2026-11-29 |
| Events | 22,141 |
| Linked Wikidata items | 33,848 |
| Linked English articles without an item | 10 |
| Linked English articles moved inside the span | 5,025 |
| Language editions with views | 198 |
| Countries with published rows | 242 |
| Sources read (portal, Action API, Analytics API, country files) | 2026-11-13 to 2026-11-30 |

| Table | Files | Rows | Size | License |
|---|---:|---:|---:|---|
| `events` | 46 | 22,141 | 2.5 MB | CC BY-SA 4.0 |
| `event_pages` | 46 | 130,767 | 2.5 MB | CC0 1.0 |
| `pages` | 1 | 33,858 | 1.0 MB | CC0 1.0 |
| `views_api` | 47 | 141,960,371 | 236.2 MB | CC0 1.0 |
| `series` | 1 | 113,231 | 0.4 MB | CC0 1.0 |
| `views_dp` | 46 | 58,811,487 | 355.9 MB | CC0 1.0 |
| `attention` | 46 | 17,225,528 | 111.1 MB | CC0 1.0 |
| `attention_summary` | 46 | 604,357 | 18.0 MB | CC0 1.0 |
| `country_status` | 46 | 3,983,044 | 23.1 MB | CC0 1.0 |
| **all** | **325** | **222,884,784** | **750.5 MB** | |

The easy-access files add 292.2 MB: `00_start_here_events.csv` (22,141 rows, 10.7 MB), its
workbook (5.0 MB), `codebook.csv` (118 rows), and gzipped CSV files of seven tables
(`attention` 208.0 MB, `country_status` 43.7 MB, `attention_summary` 18.9 MB, the rest under
3 MB each). `views_api` and `views_dp` passed 500 MB gzipped (after 113,450,996 and 42,447,546
rows) and are Parquet only. The Kaggle mirror holds the same nine tables, one file each, the
start-here files, the codebook and plain CSV files of six tables (`attention` is 1.8 GB as a
plain CSV file).

### 2. Events
By month (portal day): from 203 (2023-02) to 801 (2026-04); median 476 a month over the 46
months (475 over the 45 full months, without 2026-11).
2023-02 203, 2023-03 283, 2023-04 323, 2023-05 316, 2023-06 351, 2023-07 475, 2023-08 495,
2023-09 342, 2023-10 605, 2023-11 523, 2023-12 388; 2024-01 317, 2024-02 266, 2024-03 308,
2024-04 327, 2024-05 507, 2024-06 488, 2024-07 553, 2024-08 579, 2024-09 478, 2024-10 409,
2024-11 467, 2024-12 615; 2025-01 578, 2025-02 441, 2025-03 458, 2025-04 413, 2025-05 434,
2025-06 386, 2025-07 371, 2025-08 375, 2025-09 595, 2025-10 499, 2025-11 495, 2025-12 410;
2026-01 442, 2026-02 477, 2026-03 781, 2026-04 801, 2026-05 759, 2026-06 726, 2026-07 767,
2026-08 603, 2026-09 638, 2026-10 544, 2026-11 (to the 29th) 530.

By the portal's category heading and year. The portal used 15 headings; the 12 most frequent
are kept and 3 events under the other three are "other". Two kept headings hold 3 events
between them ("Holidays not aligned to the Gregorian Calendar" 2, "Music" 1): a paper may fold
them too.

| Heading | 2023 | 2024 | 2025 | 2026 | All |
|---|---:|---:|---:|---:|---:|
| Armed conflicts and attacks | 1,414 | 1,878 | 1,547 | 2,557 | 7,396 |
| Disasters and accidents | 745 | 855 | 981 | 1,059 | 3,640 |
| Law and crime | 707 | 869 | 1,013 | 917 | 3,506 |
| Politics and elections | 375 | 735 | 671 | 710 | 2,491 |
| International relations | 387 | 356 | 514 | 464 | 1,721 |
| Business and economy | 192 | 144 | 248 | 400 | 984 |
| Sports | 163 | 189 | 174 | 353 | 879 |
| Health and environment | 119 | 99 | 99 | 345 | 662 |
| Science and technology | 129 | 112 | 101 | 142 | 484 |
| Arts and culture | 68 | 76 | 107 | 121 | 372 |
| Holidays not aligned to the Gregorian Calendar | 2 | | | | 2 |
| Music | | 1 | | | 1 |
| other | 3 | | | | 3 |

### 3. Links per event
| Figure (per event, all 22,141 events) | Median | 10th to 90th percentile | Mean |
|---|---:|---:|---:|
| Links in all | 6 | 3 to 9 | 5.91 |
| Links in the event's own text | 4 | 2 to 8 | 4.72 |
| Links from the story headings above it | 1 | 0 to 3 | 1.19 |
| Linked Wikidata items | 6 | 3 to 9 | 5.90 |

Link rows: 130,767 (104,395 in the text, 26,372 from story headings). Events with no linked
item: 7 (0.03%), of which 6 have no link at all.

### 4. Languages
Language editions with views (an `attention_summary` row) for an event's linked items: median
10 per event (10th to 90th percentile 7 to 13; mean 10.0); 198 editions in all. English covers
22,134 events. The 10 editions that cover the most events: English 22,134; German 21,664; French
21,305; Spanish 20,683; Japanese 20,264; Italian 17,505; Chinese 14,123; Russian 12,822; Polish
11,785; Portuguese 7,766.

### 5. Attention on English event pages
130,609 English event pages (`attention_summary`, `en.wikipedia`); 10,472 (8.0%) have no lift
(a baseline under 10 views a day, or none).

| Figure | Median | 10th to 90th percentile | 2 or more | 5 or more | 10 or more |
|---|---:|---:|---:|---:|---:|
| `lift_day0` (120,130 pages) | 1.20 | 0.85 to 11.08 | 30.3% | 16.8% | 10.7% |
| `lift_day1` (120,088 pages) | 1.31 | 0.87 to 12.38 | 34.5% | 18.6% | 11.7% |
| Each event's highest day-0 or day-1 lift over its English links (22,105 events) | 6.81 | 1.36 to 83.0 | 17,628 events | | |

- **Peak day** (130,575 pages with a peak): day 0 for 30,774 (23.6%), day 1 for 29,784 (22.8%),
  later for 70,017 (53.6%).
- **Half-life**, where observed (86,717 pages): median 2 days, 90th percentile 9; censored for
  43,617 pages (33.4% of pages with a peak).
- **Median day-0 lift by year:** 2023 1.18, 2024 1.23, 2025 1.24, 2026 1.17.
- **Median day-0 lift by heading:** Sports 2.87, Politics and elections 1.91, Arts and culture
  1.66, Science and technology 1.33, Business and economy 1.17, International relations 1.17,
  Law and crime 1.16, Armed conflicts and attacks 1.13, Disasters and accidents 1.13, Health and
  environment 1.12; the two small headings 38.9 and 35.5 (1 to 2 events), "other" 0.99.

### 6. Countries
Countries on day 0 for an event's widest link (the most `countries_day0` over its English
links; 22,134 events): median 26 (10th to 90th percentile 8 to 58). Before 2024-02-15 (4,745
events): median 34 (7.4 to 66); from 2024-02-15, when Wikimedia also publishes medium and
higher-risk countries (17,389 events): median 25 (8 to 54). Events with at least one published
country row on day 0: 21,953 of 22,141 (99.2%).

`country_status` by the event's year (share of rows):

| Year | `not_published` | `tracked` | `unclear` | `appeared` | `insufficient_files` |
|---|---:|---:|---:|---:|---:|
| 2023 | 36.3% | 24.6% | 19.7% | 16.1% | 3.3% |
| 2024 | 37.3% | 27.1% | 16.6% | 19.0% | 0 |
| 2025 | 37.6% | 27.5% | 15.8% | 19.1% | 0 |
| 2026 | 41.7% | 26.1% | 16.3% | 15.7% | 0.2% |

### 7. Late edits (not in the release: the store's re-read log)
Re-reads made since the daily runs began (2026-11-14 to 2026-11-30): 17 at 7 days and 17 at
30 days. At 7 days, 12 of 17 days had a new revision: 28 events added, 6 removed and 30
reworded. At 30 days, none of the 17 days had changed. The log counts event ids, so an id that
changed shows as one event removed and one added; it holds no separate count of id changes
(at most 6, at the 7-day re-reads, and none at 30 days). The re-reads of the 2026-11-30 catch-up alone
(7 at 7 days, 7 at 30 days): 6 days changed at 7 days (21 added, 5 removed, 5 reworded), none
at 30 days.

### 8. The cost of a weekly version (not in the release: the request log)
The catch-up of 2026-11-30 brought the store from 2026-11-22 to 2026-11-29 in one `daily` run,
14:30:06 to 15:26:02 UTC (55.9 minutes from the first to the last request): 4,065 Analytics
API calls (69.8 MB), 38 Action API requests (1.4 MB), 21 country-file requests (7 files,
117.8 MB), no Wikidata request; 189.0 MB in all, every answer 200 (no error, no 429). The
Analytics calls: 333 for new items and articles, 1,466 English follow-ups, 360 for old titles
that redirect, 1,906 other-language follow-ups. One more request set fetched the country file
for 2026-11-21, which had answered 404 on 2026-11-23 and lay outside the run's 7-day retry
window (3 requests, 17.0 MB). The build of the release then took 9 minutes (the Parquet files
in about 1, the easy-access files in about 8).

### 9. The recheck
See the [method](method.md), section 4, "The recheck, scored once": two passes of the same
reader 6.88 days apart agree on 27 of 30 events on Q1 (90.0%, Wilson 95% 74.4 to 96.5;
Krippendorff's alpha 0.79, bootstrap 95% 0.50 to 1.00) and on 25 of 30 on Q2 (83.3%, 66.4 to
92.7; alpha 0.79, 0.62 to 0.94).

### 10. Use
| Read signed out | Hugging Face downloads (last 30 days) | Hugging Face likes | Kaggle views | Kaggle downloads |
|---|---:|---:|---:|---:|
| 2026-11-30 14:14 UTC, before 0.2.0 | 2,575 | 0 | 18 | 3 |
| 2026-11-30 17:36 UTC, after 0.2.0 (Kaggle version 2) | 2,575 | 0 | 20 (21 signed in) | 3 |

Hugging Face shows downloads for the last 30 days only (its all-time count read the same,
2,575, before 0.2.0); it does not publish page views.

## Release 0.1.0: coverage and sources
Source: the release's `manifest.json` (built 2026-11-23T16:18:01Z by `newsattention release
build`, code 0.1.0).

| Figure | Value |
|---|---|
| Event days | 2023-02-06 to 2026-11-22 (1,386 portal day pages) |
| Daily views | 2023-01-09 to 2026-11-22 (28 days before the first event, for the baseline) |
| Events | 21,997 |
| Linked Wikidata items | 33,672 |
| Linked English articles without an item | 7 |
| Linked English articles moved inside the span | 4,995 |
| Language editions with views | 198 |
| Countries with published rows | 242 |
| Portal pages read | 2026-11-13 to 2026-11-23 |
| MediaWiki Action API read | 2026-11-13 to 2026-11-23 |
| Wikimedia Analytics API read | 2026-11-13 to 2026-11-23 |
| Country files read | 2026-11-13 to 2026-11-23 |

The country file for 2026-11-21 was not yet published when the last day was read (2026-11-23;
it answered 404), so the events of 2026-11-20 and 2026-11-21 carry `insufficient_files` where
that day is needed. (This note first named 2026-11-22; the request log shows the 404 was for
2026-11-21. Release 0.2.0 holds that file, read on 2026-11-30.)

## Release 0.1.0: tables
Source: the release's `manifest.json` (rows, files and bytes per table; sizes in MB of 10^6
bytes, Parquet with zstd).

| Table | Files | Rows | Size | License |
|---|---:|---:|---:|---|
| `events` | 46 | 21,997 | 2.4 MB | CC BY-SA 4.0 |
| `event_pages` | 46 | 129,770 | 2.4 MB | CC0 1.0 |
| `pages` | 1 | 33,679 | 1.0 MB | CC0 1.0 |
| `views_api` | 47 | 141,581,977 | 235.8 MB | CC0 1.0 |
| `series` | 1 | 112,938 | 0.4 MB | CC0 1.0 |
| `views_dp` | 46 | 58,600,028 | 354.7 MB | CC0 1.0 |
| `attention` | 46 | 17,147,484 | 110.6 MB | CC0 1.0 |
| `attention_summary` | 46 | 600,347 | 17.9 MB | CC0 1.0 |
| `country_status` | 46 | 3,969,401 | 23.0 MB | CC0 1.0 |
| **all** | **325** | **222,197,621** | **748.2 MB** | |

The Kaggle mirror holds the same tables, one file per table (747.7 MB). The Zenodo record holds
the code and documents only (78 files).

## Release 0.1.0: `country_status`
Source: the release's `manifest.json` (counts per status over the 3,969,401 rows).

| Status | Rows | Share |
|---|---:|---:|
| `not_published` | 1,522,020 | 38.3% |
| `tracked` | 1,044,377 | 26.3% |
| `appeared` | 689,541 | 17.4% |
| `unclear` | 678,609 | 17.1% |
| `insufficient_files` | 34,854 | 0.9% |

## Release 0.1.0: moves and joined series
Source: the build summary of the tables behind the release (built 2026-11-23).

| Figure | Value |
|---|---|
| Linked English articles moved inside the span | 4,995 |
| English series joined across a moved page's titles | 4,975 |
| Series in all (item or article, and language edition) | 112,938 |
| Page-id series dropped because the article gained a Wikidata item | 1 |

## The roles: validation of rule version 1 (left out of release 0.1.0)
Source: `newsattention review-score` on the maintainer's three hand-checked sheets, 2026-11-17
(rule version 1 without Wikidata classes, frozen before any answer was read; weighted over the
frame of 21,795 events; 90% intervals from a stratified bootstrap of 10,000 resamples, seed
20261117). Aggregates only; the sheets are not published.

| | The event's own article (Q1) | The larger story (Q2) |
|---|---|---|
| Rule version 1 right, all events | 82.2% (77.2 to 86.8) | 71.2% (63.9 to 78.2) |
| "None" every time right | 86.4% (81.6 to 90.7) | 50.5% |
| Precision (the rule's page is the reviewer's) | 36% (28 of 75 sampled events, weighted 36.0%) | 59% (46 of 91, weighted 58.9%) |
| Recall (of the reviewer's pages, the rule names) | 43% (28 of 37, weighted 42.7%) | 77% (46 of 85, weighted 76.5%) |
| Right where the rule finds an `event` page | 36.0% (27.3 to 45.1) | 47.8% (38.6 to 57.2) |
| Right on the other events | 91.1% (85.5 to 96.2) | 75.7% (67.2 to 83.8) |

Both questions right together: 68.5% (61.2 to 75.4). Target: 90%. The sample: 150 events in
eight strata (year, and whether the rule finds an `event` page), 37 or 38 a year, weights from 1
in 37 to 1 in 320; the reviewer names an own article for 37 of the 150 events (about 14% of
all events once weighted). Rule frozen 2026-11-17 at 19:39:49 UTC, `roles.py` SHA-256
`a5109464712a6c79324fe1125f6ef933a1b7afceeba03abf3cf09410e32f7ac8`. The three sheets are now a
development set.

## The method's "version 1 in numbers"
Source: the [method](method.md), section 2, from the tables built 2026-11-14 (portal days
2023-02-06 to 2026-11-12; the `country_status` shares and the joined series from the rebuild
with the first daily day, 2026-11-13). These figures predate release 0.1.0's tables.

| Figure | Value |
|---|---|
| English event pages | 128,350 |
| With a baseline under the floor of 10 views (no lift) | 10,334 (8%) |
| Day-0 lift, median (10th to 90th percentile) | 1.2 (0.85 to 11.2) |
| Share with a day-0 lift of 2 or more; of 5 or more | 30%; 17% |
| Each event's highest day-0 or day-1 lift over its English links, median | 6.9 |
| Events with an English link reaching a lift of 2 or more | 17,393 of 21,814 |
| English event pages peaking on day 0; on day 1 | 30,144; 29,234 |
| Half-life, median (90th percentile), where observed | 2 days (9) |
| Half-life censored | 33% of event pages |
| Countries on day 0 for an event's widest link, median (10th to 90th percentile) | 27 (8 to 58) |
| Events with at least one published country row on day 0 | 21,640 of 21,821 |
| `country_status` rows (that build) | 3,953,727 |
| Shares: `not_published`, `tracked`, `appeared`, `unclear`, `insufficient_files` | 38.4%, 26.3%, 17.4%, 17.1%, 0.9% |
| Rows `appeared` for English pages created three days before the event or later | 84.7% (`tracked` 0.02%) |
| Day-0 lift of a `tracked` row, median (10th to 90th percentile) | 1.01 (0.69 to 2.11) |
| Rows `insufficient_files` next to a missing file (events of 2026-11-07, 11-08 and 11-12) | 3,021 |
| English series joined across a moved page's titles | 4,942 |
| Old titles of moved pages; now redirecting to their page; leading elsewhere; gone | 8,909; 6,858; 349; 332 |
| Calls for redirect views after a move | 7,116 |
| Move dates checked (at least 10 views a day on one side) | 10,142 |
| Pages that did not move changing by a factor of 5 or more on the same dates | 0.9% |
| Move dates with no such jump | 6,816 (67%) |
| Jumps after creation within 14 days; after a move from a draft | 2,229; 384 |
| Views falling after a move (before the redirect views were added) | 124 dates (287) |
| Views rising after a move | 287 dates |

## The country files (Wikimedia's documentation, as the card and the method give it)
Source: Wikimedia's README of the `country_project_page` files, read 2026-11-13.

| Figure | Value |
|---|---|
| Publication thresholds (lower, medium, higher risk) | 90, 550, 1,000 views a day |
| Pages published only above, worldwide that day | 150 views |
| 95% of counts within (lower, medium, higher risk) | about 36, 177, 353 views |
| Older method (threshold 450, Laplace noise) | United States 2023-02-06 to 2023-09-19, and seven rebuilt days of 2023 |
| Medium and higher-risk countries published from | 2024-02-15 |
| Views counted per browser and day | the first 10 |
| Baseline window; days needed for `tracked` | 28 days; 21 of them |
