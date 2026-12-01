# Automation

**As built (2026-12-01).** The dataset updates itself once a week. A job on the maintainer's
computer brings the data up to the day before, builds and checks the next version, and opens a
pull request on the Hugging Face dataset. The maintainer reviews it and merges it, and the merge
is the release. Nothing is published without that merge.

## When
The job runs on **Mondays at 10:41** (US Central time), started by the computer's scheduler
(launchd). If the computer was asleep at that time, the job runs when it wakes. A week that is
missed altogether is caught up by the next run, because each step starts where the store stops.

Wikimedia publishes the differentially private file for day D at about 02:30 UTC on D+1, and
the Analytics API's daily counts for D are normally there a few hours after D ends. A run on
Monday therefore covers the days up to Sunday.

## The steps
1. **Checks before anything is read.** The data drive is mounted and the store is on it; no
   other run is going on; no other command of the project is sending requests to Wikimedia (one
   command at a time on the computer, whatever the host); at least 5 GiB free on the computer;
   the repository is on `main` with no uncommitted change. With delivery on, the job's own
   Hugging Face token is checked first (a read-only `whoami`: it may read the dataset and open
   pull requests on it, nothing else), and no pull request may be open on the dataset.
2. **The previous version.** The version named by the `manifest.json` on the dataset's `main`
   branch (read signed out), and its pack, kept locally, checked against `main` file by file by
   SHA-256. The next version is its patch number plus one (0.2.1, 0.2.2, and on).
3. **`newsattention daily`** brings the store up to the day before: the portal's day pages from
   the day after the last one read, the re-reads due 7 and 30 days after a day, new linked
   titles, the English move log, the country files (and, for at least 14 days, any file that
   was missing or empty), and the language views (new items over the whole span; follow-ups
   at days 1, 7 and 28 in English and at day 27 in the other languages). Every request goes
   through the project's client (User-Agent, backoff, `maxlag`, the request log). Caps for one
   run: 10,000 Analytics API calls, 1 GB of downloaded files and 500 Wikidata calls, with 0.8 s
   between requests. A day of news takes about 650 Analytics calls and one country file of
   about 17 MB, so a week takes about 4,500 calls and 120 MB, and the caps leave room for two
   weeks. When none of the run's answers reaches the day before (the API had not published
   it yet), the run records its calls, and those days count as not fetched, not as zero
   views, until a later follow-up reads them.
4. **The tables**: rebuilt from the store (the previous build is kept aside), then validated.
5. **The pack**: `release build --previous` writes the next version. A file whose rows are the
   same as in the previous version is carried over byte for byte (compared by a hash of the
   rows, never of the bytes), so a version replaces only the files that changed. Then the
   Kaggle folder is prepared (it is not sent), `release compare` lists the files new, changed
   and removed, and the checks run: `release check` (every file against the manifest, the
   licenses, no event text in a CC0 table, no country row below the published threshold, the
   easy-access files regenerated from the Parquet files and compared by SHA-256), a scan for
   secrets, and the Hub's validator on the card.
6. **The summary**, in counts only: requests and bytes by kind, the days read, the re-reads,
   the country files still missing, and the files new, changed and removed.
7. **Delivery**: a **draft** pull request on the dataset with the new and changed files and
   the removals. Its description gives the counts and ends with "checks: all passed". The job
   then reads the pull request back signed out and checks every file by SHA-256, and checks
   that every commit on the dataset holds files of released versions only.

**When a step fails**, the job stops, sends nothing, and leaves one notice (an issue titled
"Weekly update stopped" on the GitHub repository, or a comment on it while it is open, or else a
notification on the computer). It never
retries on its own; the next Monday runs again. A pull request that is still open on Monday
stops the next run until the maintainer merges or closes it.

## Versions and where they go
| Where | Cadence | What |
|---|---|---|
| Hugging Face | weekly (patch versions 0.2.1, 0.2.2, ...) | a pull request the maintainer merges; not tagged |
| Hugging Face | minor versions (0.1.0, 0.2.0, 0.3.0, ...) | tagged `vX.Y.0`, in a session by hand |
| Zenodo | with each minor version | the code and documents (no data), through a GitHub release |
| Kaggle | monthly, by hand | the same tables, one file each |

A weekly version is pinned by its commit on the dataset, given as `revision=` to
`load_dataset`: the commit in its history titled with the version and the pull request, such
as "NewsAttention 0.2.1 (#2)".

## Why a computer and not a hosted runner
The store (the portal's day files, the link cache, the request plan and its progress) and the
raw country files are several gigabytes and are rebuilt into tables of about 750 MB each week.
They live on the maintainer's computer and its data drive; a hosted runner would have to fetch
or cache all of it for every run. The computer also keeps the project's one-command-at-a-time
rule for Wikimedia in one place.

## Does it need a language model?
Only for one question: which linked article is the event's own article. The portal links an
event to many pages (6.4 on average in the prototype), most of them general pages such as a
country or a political party. Rules came first (the article was created around the event, it is
the nearest story heading, its views jump on the event day). Against a weighted hand-checked
sample of 150 events, rule version 1 (without Wikidata classes) is right for 82% of events on
the event's own article and 71% on the larger story, below its 90% target; see the method. The
roles stay out of the release, and the weekly job uses no model.

## Costs
None in money: the job runs on the maintainer's computer, and storage on Hugging Face, Kaggle
and Zenodo is free at this size. A week's run takes about an hour of requests (at 0.8 s apart)
and about 15 minutes of building and checking.

A weekly pull request holds about a third of the version's bytes. `views_api` changes in every
month whenever a newly linked article has an item (its views are read over the whole span), and
is about 240 MB; the current year's CSV files, the start-here files and the newest months of the
other tables add about 110 MB. Version 0.2.1, the first weekly version, also split the CSV files
by year and uploaded 539 MB of 1,043 MB.
