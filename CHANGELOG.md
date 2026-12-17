# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed
- The card's "How to cite", the README, `CITATION.cff` and the data card give release 0.3.0's DOI
  for the code and documents on Zenodo (10.5281/zenodo.25333465).
- The card's "Corrections" names a third one, the first by date: version 0.2.1 read 2026-11-30 as a
  day without views (660 series, 386 events), corrected in 0.2.2. Counts:
  `docs/corrections-0.2.2.json`.
- The Kaggle mirror's description carries the same section "Corrections"; `release check` fails
  when it does not, or when the description is longer than Kaggle's 20,000 characters.

## [0.3.0] - 2026-12-17

Version 0.3.0 holds the same days as version 0.2.3 (22,337 events from 2023-02-06 to 2026-12-13;
daily views from 2023-01-09 to 2026-12-13), with two corrections of the views by language edition
and of the measures made from them. Versions 0.1.0 to 0.2.3 all held the uncorrected values; use
0.3.0 or a later version. The code changes below are those since 0.2.1: the weekly versions 0.2.2
and 0.2.3 changed the data only.

Published on Hugging Face by pull request #6 (commit `9e4101c5`, tag `v0.3.0`): 224,107,852 rows in
332 Parquet files, 193 of them carried over from 0.2.3. Built by the code at commit `75efb66`.

### Corrected
- **Wikimedia's re-run of its bot detection, 2026-06-20 to 2026-10-27.** The Analytics API's
  per-article counts of those days were replaced while the store was first filled, and are read
  again in this version (120,247 calls, 14 to 16 December 2026). 7,941,046 daily counts change,
  in 112,597 of 113,728 series; the total over those days rises by 0.2%. 2,030,917 `attention`
  rows and 85,973 `attention_summary` rows change with them, for events from 2026-06-07 to
  2026-11-24.
- **Views under an old title counted twice.** 36,304,090 views of 478 English series on 607 days
  are no longer added twice (in 0.1.0, 477 series and 605 days). 3,043 `attention` rows and 973
  `attention_summary` rows change.
- Together they change the start-here summaries of 2,787 events. Every other table is the same as
  in 0.2.3. All counts: `docs/corrections-0.3.0.json`.

### Added
- The corrections are part of a release: `release.CORRECTIONS` names each one once, the card of
  its version and of every later one lists it in a section "Corrections", the version's
  `manifest.json` carries it under `corrections`, and `release check` fails when either does
  not. `docs/corrections.md` logs the corrections made, and the method says what was read again.
- `docs/paper-facts-0.3.0.json`: the paper's figures computed from this version, with a short
  comparison in `docs/paper-facts.md` of what the corrections alone change.
- `newsattention refetch plan`, `refetch run` and `refetch status`: ask the Analytics API again
  for days it changed after the store read them. Wikimedia re-ran its bot detection over
  2026-06-20 to 2026-10-27 in the per-article data while the store was first filled; the plan
  reads the store alone and asks once per series, old title and redirect title for the days
  of that window that come from a call made before 2026-11-23 15:23 UTC. `--dry-run` only
  counts (on the store of 8 December 2026: 120,247 calls, 33.4 hours at 60 a minute). `run`
  sends the written plan in resumable slices (`--max-calls`, `--until`, `--rate` up to 120 a
  minute) that stop between two calls, never in the weekly jobs' windows (Mondays 10:30 to
  13:00 and Tuesdays 10:00 to 13:00 Central) nor while another command holds the command lock.
  The new answers are follow-ups: each replaces the days it asked for, and the stored answers
  stay as they are. `docs/automation.md`, "A refetch".
- The shared Wikimedia lock: every request takes its turn in one lock file with the other
  Wikimedia clients on the computer (`WIKIMEDIA_LOCK_FILE`; one request at a time, 0.35 s
  apart). A client's own slower pace is never written into the file.
- `newsattention api-unpublished --partial`: records a range in which some calls returned the
  day (a run the day check stopped), so that the follow-ups read the day again for every call
  of it.
- `newsattention api-unpublished --from I --to J --day D`: records, with no request, the calls of
  a past run that were made before the Analytics API published day D, so that they are asked
  again (see Fixed).
- The day check: after its Analytics API calls, `daily` says whether the day before came back
  for every call, for none or for some (each call's last day against its own day before, over
  the whole run, over each tenth of it and as calls in a row). On *some*, which means the API
  was publishing that day during the run, `daily` stops with exit code 75 and a message that
  gives the counts and the repair; it records nothing, and no stored answer or status line
  changes. The run's summary holds the counts (`api.day_check`). `docs/automation.md` gives the
  thresholds and the six runs they come from.

### Changed
- `daily` remembers a day-check stop (`api/day_stops.jsonl` in the store) and refuses to start,
  with exit code 78 and the repair in its message, until the stopped run's calls are recorded
  for re-reading; it refuses the same way while a refetch slice left calls planned and not
  sent. A later run used to judge its own calls only, so an unrepaired stop left those calls
  counted as fetched.
- Once a refetch call is stored, `weekly next-version` and `release build` refuse every version
  under the refetch's release ("a refetch is in the store: build 0.3.0 by hand first"), so no
  weekly patch version mixes days read again with days read before.
- The card names the tag `v0.3.0`, and its example of loading a tagged version uses it.
- `docs/automation.md` describes the weekly update as built (the job, its checks, its steps,
  where each version goes and what a week costs); `docs/data-card.md` describes version 0.2.1;
  `docs/release-layout.md` gives the yearly CSV files and the weekly versions; the README gives
  the weekly status. The card names a weekly version's commit as the dataset's history titles
  it, such as "NewsAttention 0.2.1 (#2)".

### Fixed
- Two calls through the same old title of a moved page over the same days were summed in the
  tables. A later call now replaces the days it asked for, as a call through a redirect title
  already did. In version 0.2.2 this counted views twice in 478 English series on 607 days,
  mostly the day of a move (36.3 million views in all, more than half of them in five series),
  and changed 3,037 `attention` rows and 973 `attention_summary` rows (20 of them in other
  editions, through `languages_lift2`); no other table changes. Version 0.3.0 carries the
  correction (above).
- A follow-up answered with no views at all never reached the tables, so its days kept the
  earlier answer; it now sets them to zero (no series of version 0.2.2 changes).
- An update run before the Analytics API had published the day before counted that day as
  fetched with no views, since the API answers a range with the days it has. The run now
  records such calls (`api/unpublished.jsonl` in the store; the status lines and the raw
  answers stay as written), the series end at the last day published, and the next follow-ups
  ask for the later days again; the weekly summary says when it happened. Version 0.2.1 has the
  error for 2026-11-30, within 386 events: 660 series; 2,403 `attention` rows; the 2,403
  `attention_summary` rows of the same event-series pairs, 1,449 of them with a half-life that
  ends on the zero day (339 events), 169 with `excess_7` and 135 with `excess_28` counting the
  day as 0 views, and 51 day-0 and 100 day-1 rows read as 0 views; and the start-here
  summaries of 62 events, 54 of them with such a half-life (see the data card).

### Removed
- `.github/dependabot.yml`: Dependabot no longer opens pull requests. Action versions are
  updated by hand, still pinned to full commit SHAs, and the comment at the top of `ci.yml`
  says so.

## [0.2.1] - 2026-12-01

Version 0.2.1, the first weekly version, is published on Hugging Face by pull request #2
(commit `b8b84b2f`; weekly versions are not tagged, and have no Zenodo or Kaggle version). It
holds 22,152 events from 2023-02-06 to 2026-11-30 and their daily views from 2023-01-09 to
2026-11-29 (222,931,922 rows in 325 Parquet files). Its gzipped CSV files are split by year
(below), so 0.2.0's `csv/<table>.csv.gz` files are gone; 268 of 0.2.0's 325 Parquet files are
carried over byte for byte. It was built by the code at commit `a96dbc7`, whose changes are
listed here; the package itself keeps version 0.2.0, since a weekly version changes the data
only. It reads 2026-11-30 as a day with no views for 660 series, and its measures and start-here
summaries of 386 events with it (see Fixed under Unreleased).

### Added
- `release build --previous PACK`: a Parquet file whose rows are the same as in the previous
  version's pack (compared by a hash of the rows, never of the bytes) is carried over byte for
  byte and keeps naming the version that wrote it, so a new version replaces only the files
  whose rows changed. The manifest records each file's rows hash (`rows_sha256`) and the
  version that last changed it (`changed_in`); `release check` holds every file to both.
- `release compare --pack NEW --previous OLD`: the files new, changed, unchanged and removed
  between two packs, and the bytes a pull request would upload.
- `newsattention weekly`: the weekly update's own steps, with no request: `next-version` (the
  next patch version after the dataset's), `missing` (the country files still missing, those
  asked for again and those no longer asked for) and `summary` (the run's requests and bytes,
  days, re-reads, missing country files and files new, changed and removed; counts only).
- `daily --summary FILE` also writes the run's counts as JSON.
- `docs/paper-facts.md`: the 0.2.0 sections (coverage and tables, events by month and by heading
  and year, links, languages, attention on English event pages, countries, late edits, the cost
  of a weekly version, the recheck, use), computed by `newsattention paper-facts` from the
  published release; the full output in `docs/paper-facts-0.2.0.json`.
- The method, section 4: the recheck, scored once (agreement of two passes by the same reader,
  with Krippendorff's alpha, and what it means beside rule version 1).

### Changed
- The gzipped CSV files are split by year: `csv/<table>/<table>-YYYY.csv.gz`, one file per year
  of the event's date, for `events`, `event_pages`, `attention`, `attention_summary` and
  `country_status`; `csv/pages.csv.gz` and `csv/series.csv.gz` stay one file each; `views_api`
  and `views_dp` stay Parquet only. The rows are sorted, and a file whose content did not
  change is carried over from the previous version, so a weekly version replaces only the
  current year's files. This renames 0.2.0's CSV files. The Kaggle mirror keeps one plain CSV
  per table (the years joined). The card's R and Python lines read every year with a wildcard.
- The daily update asks again for a missing country file for 14 days (was 7), so a file missing
  at one weekly run is asked for at the next.
- `validate` skips a folder's `superseded/` builds.
- The card's Updates section: a new version each week by a pull request that the maintainer
  merges, the files carried over between versions, and how to pin a weekly version by its
  commit.
- `docs/data-card.md` describes release 0.2.0 as published, with its DOI and the easy-access
  files; `docs/release-layout.md` describes the easy-access files and which versions are tagged.
- The method: an event whose id changes is logged as one removed and one added (the log holds no
  separate count of id changes). `docs/paper-facts.md`: the country file missing from release
  0.1.0 was 2026-11-21's, not 2026-11-22's.
- The README and `CITATION.cff` give release 0.2.0's Zenodo DOI (10.5281/zenodo.24691490) beside
  the all-versions DOI; the next card names it too (`citation.ZENODO_RELEASES`).

### Fixed
- The cover test compares the PNG header and the decoded pixels, not the compressed bytes
  (another zlib, such as zlib-ng, compresses the same pixels into other bytes).
- A gzipped CSV file of the easy-access layer is held to its size limit after gzip closes too.

## [0.2.0] - 2026-11-30

Release 0.2.0 is published on Hugging Face (tag `v0.2.0`), with a new version of the Kaggle
mirror. It holds 22,141 events from 2023-02-06 to 2026-11-29 and their daily views from
2023-01-09 to 2026-11-29 (222,884,784 rows in 325 Parquet files), and the easy-access layer:
a start-here CSV file and workbook with one row per event, `codebook.csv`, and a gzipped CSV
file of every table but `views_api` and `views_dp` (each over 500 MB), which stay Parquet only.
The role columns are still not in it.

### Added
- `newsattention review-recheck-score`: how often two passes of the same reader agree on the
  recheck copy, matched with the first sheets by event id through the sample design and the
  recheck key. For each question it gives the agreement with a Wilson 95% interval,
  Krippendorff's alpha (nominal) with a bootstrap 95% interval over events, the same two for
  "a page" against "none", and the sample-weighted agreement beside them; and the days between
  the two passes from the workbooks' saved times. It reads only the answer cells and whether a
  note exists, writes aggregates only, and refuses to score a second time.
- `newsattention.reliability`: Krippendorff's alpha for nominal values, the Wilson interval and
  a seeded percentile bootstrap, with the standard library only (checked against Krippendorff's
  published examples, 0.095 and 0.743).
- The easy-access layer, in every release from 0.2.0 (`newsattention.access`): beside the Parquet
  files, which stay the full release and the only files the card's configurations read,
  - `00_start_here_events.csv`: one row per event, the `events` columns, the address of the
    revision read, and per-event summaries taken from existing measures only (links, linked
    items and English links; the highest day-0 and day-1 lift over the English links with that
    link's order, peak day and half-life; the most countries on day 0 and languages with a lift
    of 2); CC BY-SA 4.0 as a whole;
  - `00_start_here_events.xlsx`: the same rows, with a Read me sheet and a Fields sheet;
  - `codebook.csv`: every column of every table and of the start-here file, with its type,
    meaning, allowed values and license;
  - `csv/<table>.csv.gz`: each table as one gzipped CSV, unless it passes 500 MB (that table
    stays Parquet only, and the card says where the views around each event are as CSV).
  The manifest lists them (`access_files`); `release check` fails when one is missing and
  regenerates each from the Parquet files to compare it by SHA-256; the card and the Kaggle
  description open with "Start here" (which file for which need, how to open each in Excel,
  SPSS, Stata, R and Python, and three lines each of R and Python that join `events` with
  `attention_summary`); the Kaggle folder carries the start-here files, the codebook and a
  plain CSV of each table up to 500 MB.
- `newsattention.workbook`: data workbooks (.xlsx) with the standard library, within Excel's
  limits, the same bytes for the same rows.
- `newsattention paper-facts`: the data paper's figures computed from a built release (coverage
  and tables, events by month and by heading and year, links per event, language editions per
  event, attention on English event pages, countries); the late edits and a catch-up's cost
  only from the logs given, marked as not in the release.

### Changed
- Version 0.2.0 (built as 0.2.0.dev0). The README, `CITATION.cff` and `.zenodo.json` cite the
  latest released version, 0.2.0, released on 2026-11-30.
- Every card names the Zenodo DOI of the code and documents for all versions; the release date
  and the version's own DOI are added once they are known.
- The card's "How to cite" gives, after the citation and the BibTeX entry, the release date and
  the Zenodo DOIs of the code and documents (no data table); the card gives the Kaggle mirror's
  address; "Corrections and removals" says that the issue forms need a free GitHub account and
  names the dataset's Community tab on Hugging Face as a second route; "Sources" says that no row
  is produced or labeled by a language model.
- The README and `CITATION.cff` give the Zenodo DOIs (all versions and release 0.1.0).
- `docs/paper-facts.md`: every figure the card and the method give, with where it comes from and
  when; the data card document describes release 0.1.0 as published, with its addresses.

## [0.1.0] - 2026-11-24

Release 0.1.0 is published: the dataset on Hugging Face
(https://huggingface.co/datasets/obadakr/newsattention, tag `v0.1.0`), with a mirror of the same
tables on Kaggle (https://www.kaggle.com/datasets/obadakraishan/newsattention). It holds 21,997
events from 2023-02-06 to 2026-11-22 and their daily views from 2023-01-09 to 2026-11-22; the
role columns are not in it.

### Added
- The repository is public (2026-11-24); `main` is protected by the four CI checks (Python 3.10
  to 3.13), and every change goes through a pull request.
- `newsattention.citation`: the data set's citation, defined once (APA 7 for a data set, with
  the version, and the same as a BibTeX entry). The card's and the Kaggle description's "How to
  cite" open with it, then the BibTeX entry, then the credit to Wikipedia's contributors;
  `release check` fails when either does not open with it.
- `release card` writes the card and the Kaggle description again from a pack's manifest,
  leaving every data file as it is.
- `release build` writes a version's files from the tables into `data/release/VERSION/`: the
  nine tables (one file per month for the large ones), a `manifest.json` with every file's
  rows, size and SHA-256, each table's license and the first and last day each source was
  read, a `LICENSES.md` that gives the license of each table and column, and the dataset card.
  Each Parquet file names its table, license and version in its metadata; the event files
  carry the credit line. The role columns (`role`, `role_confidence`) do not ship.
- `release check` fails on a role column, a file outside the manifest or different from it, a
  table without its license, event text in a CC0 table, a country row below the smallest
  published count (a zero or a filled row), a row the removal list names, and a raw HTML tag or
  the wrong configurations in the card.
- `release kaggle` writes the Kaggle mirror's folder (one Parquet file per table, the same
  `LICENSES.md`, a manifest, `dataset-metadata.json` and a cover drawn by code at 560 by 280).
- `page visibility` and `page headings`: signed-out checks of the dataset's Hugging Face page
  (no token, no cookie, no netrc login).
- The removal list `data/removals.csv` (empty), which every release build reads, and two issue
  forms (a correction and a removal request, answered within 14 days), with
  `docs/corrections.md` saying what happens to each.
- `.zenodo.json` for a Zenodo record of the code and documents only.
- `validate` accepts a released `event_pages` file that lacks both role columns (the release
  leaves them out); a file with one of them and not the other still fails.
- `review-key`: the rule's answers for the sampled events from the current code, with the
  Wikidata classes or without them (`--without-classes`), recording the rule's version and the
  SHA-256 of `roles.py`; it refuses when the tables show an event's links otherwise than its
  sheet did.
- `review-score`: compares the rule's answers with filled sheets. For each question it gives
  the weighted share right over all events, with a 90% interval from a stratified bootstrap,
  by stratum, year and the rule's confidence, and the three kinds of difference (the rule
  names a link where the hand answer is none, the reverse, or both name different links). It
  prints and writes aggregates only; `--differences` also writes the differences by event
  number (no titles, no text). It refuses a key made with another `roles.py`, and with
  `--freeze` a `roles.py` other than the frozen one.
- `review-recheck`: a blind copy of some sampled events for a second pass by the same reader,
  drawn within the strata in proportion to the sample (seeded, without looking at any answer),
  in a new order with new numbers, and its key in a separate file.
- `daily` follows English series up at days 1, 7 and 28 (the day-1 follow-up is new: day-0
  views of an item already in the plan arrive the next day instead of a week later), and every
  other language once, at day 27 of an event (days 0 to 27, on the 28th day). Other-language
  measures of an event are complete 28 days after it.
- Linked English articles with no Wikidata item get an English call by title over the span and
  the same follow-ups; their series is named by the page id.
- Docs: the method records the hand check of the roles as done (the frame, the weights, two
  development checks, the freeze and the scores of rule version 1, which is below its 90%
  target on both questions); the data card carries the build of 2026-11-17 and the roles'
  measured limits; the automation page gives what a daily run costs.

### Changed
- The roles are left out of the first release: rule version 1 scored below its target, and
  below answering "none" every time on the event's own article. The method records the
  comparison with precision and recall; the three hand-checked sheets are now a development set.
- The release layout (one configuration per table, one split, monthly files) and the licenses
  (CC0 1.0 for every table but `events`, CC BY-SA 4.0 for the event text) are decided.
- CI runs the full Python matrix (3.10 to 3.13) when the workflow is started by hand; pushes
  and pull requests still run 3.12 only.
- The data card describes release 0.1.0 as built on 2026-11-23 (events through 2026-11-22).
- `series`, `attention` and `attention_summary` gain a `page_id` column, and `qid` may be empty
  in `views_api`, `series`, `attention` and `attention_summary`: such a row is an English
  article with no Wikidata item, named by its page id. A page-id series is left out once the
  article has an item, since its views are then under the item.
- The portal parser renders the six templates the backfill met without a rule (`#expr`,
  `AFL`, `INRConvert`, `Renminbi`, `circa`, and `unreliable inline`, which is dropped).
- One Wikimedia command at a time: every command that sends requests takes a lock on one file
  for as long as it runs; a second command stops with a plain message naming the holder, or
  queues with `--wait`. `--cap-action` and `--cap-wikidata` cap Wikipedia's and Wikidata's API
  apart.
- `daily` catches up: each step starts where the store stops (portal days after the last one
  read, the move log, country files after the last one known), and the 7-day and 28-day
  follow-ups are worked out from what each series already covers, so a run after missed days
  loses nothing.
- Each language-view call records the days it asked for; `series` (new table) gives, per item
  and language, the first and last day fetched, and the measures stop at a series' last day
  instead of reading unfetched days as zero. Calls made before this have their last day in
  `store/api/meta.json`.
- `country_status`: when neither day 0 nor day 1 has a row and one of them has no country file,
  the status is `insufficient_files`, not `not_published`.
- The `pages` table lists only articles that a current event links.
- Roles (`newsattention.roles`, rule version 1): every event page gets `event` (the article
  about this happening, at most one per event), `story` (the larger ongoing story) or
  `context`, with a confidence (`high`, `medium`, `low`) from how many stored signals agree:
  page creation against the event day, moves into the articles, the Wikidata class (by the
  head word of its English label), the event's year in the title, words shared with the
  event's text, a jump in views, and whether the text or a story heading links it. No model.
  `event_pages` gains `role_confidence`.
- `api-backfill --max-calls N` stops at the first chunk boundary after N calls, so a long run
  can be done in slices and another command can take the lock in between.
- `review-sheets`: draws the hand-checked sample (150 events, seeded, spread evenly over 2023 to
  2026, half where the rule finds an `event` page), writes three blind sheets of 50 and a guide,
  and keeps the rule's answers in a separate answer key that the sheets never reference. A
  separate design file records the frame, the strata and each sampled event's chance of being
  drawn, so later rules can be scored with weights; `--through` ends the frame on a given day,
  and the command refuses to draw again over existing sheets.
- Review sheets (`newsattention.review`): `.xlsx` workbooks written with the standard library,
  with a guide tab and one block per event (date, category, text, numbered links that open the
  article) and two dropdowns per event; `review-check FILE...` reads filled sheets back and
  reports what is missing or invalid by event number, never by title (`--answers` keeps them).
- `links` (and so `daily`) asks again about a linked article that had no Wikidata item, once
  the answer is a day old: new articles often get their item a day or two late, and language
  views are planned per item. `daily` plans the old titles of a new item whose page moved.
- `classes`: the Wikidata "instance of" classes of every linked item, and for three tiers of
  classes their English label and "subclass of" values, in batches of 50; resumable, and it
  stops rather than pushes when Wikidata stays lagged.
- `old-titles`: plans the views that reach a moved page through its old titles after each move,
  for old titles that now redirect to the same page (a title that became another article is
  left out). The series add those views, a later call replacing the days it asked for, and
  `daily` follows them up with their page.
- Backfill commands, each resumable: `portal-backfill` and `reread` (each day read again 7
  and 30 days after it ends; a changed revision replaces the day's events and every read
  stays on record), `reparse` and `parse-report` (what the parser could not read, by month),
  `links`, `pages` (creation dates estimated from page ids, checked on a random sample, and the
  English move log), `dp-download` and `dp-filter` (the country files, with the documented
  gaps and each day's smallest count per country recorded), `plan` (append-only) and
  `api-backfill` (raw chunks of 250 calls).
- Docs: the data card and the method carry the numbers of version 1 as built (portal days
  2023-02-06 to 2026-11-12); the sources page records the request rates the backfill met.
- The client's spacing between requests counts from when a request really starts: a sleep
  that ended late made the next request up to about 34 ms early.
- `api-check`: checks, without a request, that every planned language-view call has its saved
  result: each chunk is read in full and compared with the plan and the status log (row count,
  identity, dates inside the span, no day twice), and the indices to fetch again are listed.
- Raw files, the store's state files (progress, status, revisions, coverage, country rows) and
  the request log are flushed to the disk before a run moves on (`F_FULLFSYNC` on macOS, which
  also empties the drive's cache; `fsync` elsewhere). A chunk of language views is on the disk
  before its status and progress lines are written, so an external drive that drops off stops
  the run instead of losing a chunk.
- `tables`: events, event_pages, pages, views_dp, views_api (moved English pages joined across
  their titles and flagged), attention, attention_summary and country_status, as Parquet files
  by month; `validate` checks Parquet files and folders.
- The accepted measures: baseline, lift with a floor of 10 views, excess views over days 0 to
  7 and 0 to 28, peak day, half-life (censored), breadth, and `country_status` (tracked,
  appeared, not_published, unclear, insufficient_files).
- `daily`: yesterday's portal page, due re-reads, new links, the move log, the new country file
  (missing files retried for a week, and a file that comes late filtered when it arrives), and
  language views for new items and for 7- and 28-day
  follow-ups, one summary line per step.
- Story links carry their heading level; heading variants map to the ten standard headings;
  currency, unit, ship, magnitude and formula templates are rendered.
- The client retries timeouts and dropped connections, caps groups of hosts together (every
  `/w/api.php` request), counts only file downloads against the byte cap, and logs times in
  milliseconds.
- New dependencies: pyarrow (Parquet tables) and numpy (series arithmetic).
- Project skeleton: Apache-2.0 license, README, citation draft, CI on Python 3.10 to 3.13 with
  SHA-pinned actions, and Dependabot for the actions.
- `newsattention.client`: a sequential client for Wikimedia hosts. Every request carries the
  project's User-Agent with a contact URL, backs off on HTTP 429 and 5xx (honoring
  `Retry-After`), sends `maxlag` to the MediaWiki Action API, counts against call and byte
  caps, and is written to a request log (time, method, host, path, status, bytes). A 403 stops
  that source. Downloads are written once and made read-only.
- `newsattention.schema`: the Event, EventPage, Views and Attention tables as frozen pydantic
  models, and `newsattention validate FILE` for `.jsonl` and `.csv` files, including the unique
  key of each table.
- `newsattention.portal`: reads Current Events Portal day pages as wikitext with their revision
  ids and parses headings, events, story headings above nested events, article links and the
  cited news domains (archive links are unwrapped). Both the current and the older page layouts
  are read.
- `newsattention.wikidata`: linked titles to canonical titles, page ids and Wikidata ids (after
  redirects), Wikidata ids to titles in other languages, and page ids to titles on any language
  edition, in batches of 50.
- `newsattention.dpviews`: streams a daily differentially private page-view file and keeps the
  rows of chosen Wikidata items; reads the seven-column files in use and the six-column layout
  in the README; reads the dataset's directory listing.
- `newsattention.pageviews`: per-article daily views from the Analytics API (all access, human
  users), with zero days filled in only up to the last complete day.
- `newsattention.measures`: baseline (median of the 28 days before), lift, peak day, half-life
  and breadth.
- `newsattention sample`: builds a small linked sample step by step; each step is skipped on a
  re-run, so no request is spent twice; an event keeps one row per article when two of its
  links reach the same article through a redirect. `newsattention sizes` reports the size of a full
  backfill of the differentially private files from their directory listings.
- The client keeps a minimum interval between requests (0.35 s from the command line), under
  the Analytics API's limit of 200 requests a minute for clients identified by User-Agent.
- Documentation: prior art, sources, licenses, method (draft), automation (design), data card
  (skeleton) and ethics. The method re-reads each portal day after 7 and after 30 days.
