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
   SHA-256. The next version is its patch number plus one (0.2.1, 0.2.2, and on). While a
   refetch is in the store and its release is not built (see "A refetch" below), no patch
   version is built: the job stops here, with "a refetch is in the store: build 0.3.0 by hand
   first" in its log.
3. **`newsattention daily`** brings the store up to the day before: the portal's day pages from
   the day after the last one read, the re-reads due 7 and 30 days after a day, new linked
   titles, the English move log, the country files (and, for at least 14 days, any file that
   was missing or empty), and the language views (new items over the whole span; follow-ups
   at days 1, 7 and 28 in English and at day 27 in the other languages). Every request goes
   through the project's client (User-Agent, backoff, `maxlag`, the request log) and takes its
   turn in the shared Wikimedia lock, which other clients on the computer use too (see "The
   shared lock" below). Before its first request, `daily` refuses to start (exit code 78) while
   an earlier run's day-check stop is not repaired, or while a refetch slice left calls planned
   and not sent; its message gives the command that repairs it. Caps for one
   run: 10,000 Analytics API calls, 1 GB of downloaded files and 500 Wikidata calls, with 0.8 s
   between requests. A day of news takes about 650 Analytics calls and one country file of
   about 17 MB, so a week takes about 4,500 calls and 120 MB, and the caps leave room for two
   weeks. When none of the run's answers reaches the day before (the API had not published
   it yet), the run records its calls, and those days count as not fetched, not as zero
   views, until a later follow-up reads them. When only some of them reach it (the API was
   publishing the day while the run was going on), the run stops with exit code 75: see "The
   day check" below.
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

### The day check
The Analytics API answers a range of days with the days it has. A call made before a day is
published therefore looks like a call for a page nobody read that day, and one call cannot tell
the two apart. So after its calls `daily` looks at all of them together: among the calls that
asked through the day before and have views the day before that, how many returned the last
day, against the same share one day back. It then says one of three things:

- **every**: the last day came back as often as the day before it did. The run goes on.
- **none**: no call returned it. The API had not published it; the run records its calls (step
  3), goes on, and a later follow-up reads the day.
- **some**: the API was publishing the day while the run was going on. The calls made before it
  was there hold it as a day without views. `daily` stops with **exit code 75** and a message
  that gives the counts, the plan indices and the repair. It records nothing and no table is
  built; its calls stay in the store as they were answered, and no stored answer or status
  line is changed.

A run counts as *every* when all three tests pass (`DAY_CHECK_*` in `backfill.py`):

| Test, over the calls with views the day before | Four usual runs | Two runs before publication | Passes when |
|---|---|---|---|
| Share that returned the last day, against the same share one day back | 0.24 points over to 0.11 under | 98.8 and 99.6 points under | at most 5 points under |
| The same in each tenth of the run, in the order of the calls, against that tenth's own share one day back (tenths with 20 or more such calls) | at most 1.4 points under | 100 points under | at most 10 points under |
| Most such calls in a row without the last day | 1 and 2 | 733 and 800 | at most 10 |

The usual runs are those of 17, 23 and 30 November and 7 December 2026 (2,035 to 4,026 calls
each); the two others were made at about 03:00 UTC on 1 and 8 December 2026 (747 and 807
calls), before the API had the day before. The last tenth of a run holds the old titles that
redirect to a page; they have little traffic and return the last day for 93 to 97% of their
calls, as they do one day back, which is why each tenth is judged against itself. A run with
fewer than 20 calls with views the day before is judged by the third test alone.

On those four runs, a run that starts before publication (its first calls lose the day) is
caught from the eleventh such call on. What the check does not catch: a day that is missing for
fewer than one call in ten within a tenth of the run, and never for eleven calls in a row.

After a stop, the message names the first call that returned the day. The calls before it can
be recorded as made too early with `newsattention api-unpublished --from I --to J --day D` (it
records a range only when none of its calls returned the day), and the follow-ups read the day
again for them. `newsattention api-unpublished --from I --to J --day D --partial` records a
range in which some calls returned the day, such as the whole run: every call of it then counts
as fetched up to the day before, and the follow-ups read the day again for all of them. This is
the only repair when the first call of the run returned the day.

The stop is remembered (`api/day_stops.jsonl` in the store). A later `daily` judges its own
calls only, so it refuses to start (exit code 78, with the repair in its message) until records
for that day cover the calls made before the first one that returned it, or the whole run.

### The shared lock
Every request of the project's client, and of other Wikimedia clients on the same computer
that follow the same protocol, takes its turn in one lock file (`WIKIMEDIA_LOCK_FILE`, by
default `~/Library/Caches/wikimedia-clients/request.lock` on macOS): an exclusive `flock`, a
wait until the time the file names, the request, then the time 0.35 s after the request's start
written for the next one. Together the clients stay one request at a time and at most about 171
a minute. A client's own slower pace (the weekly run's 0.8 s, a refetch's `--rate`) spaces its
own requests only and is never written into the file. The project's own command lock (one
newsattention command at a time) stays as it was.

### A refetch
Wikimedia re-ran its bot detection over 2026-06-20 to 2026-10-27 in the per-article data the
Analytics API serves, and loaded the new values while the store was first filled (13 and 14
November 2026). A **refetch** asks again for such days. `newsattention refetch plan` reads the
store alone and plans one call per series under its current title, per old title and per
redirect title whose stored days in the window come, for at least one day, from a call made
before 2026-11-23 15:23 UTC (when the API held all of the re-run); each call asks only for the
days from the first such day to the last. A call's time is the time its raw chunk file was
written. With `--dry-run` it only counts: calls by kind and group, days, and hours at 60 and
120 calls a minute. Without it, the plan is written once to `api/refetch/<name>/` in the store.

`newsattention refetch run --max-calls N --until TIME --rate R` sends the planned calls in
slices. Each batch, at most one chunk, is added to the usual plan just before it is sent, so the
new answers are follow-ups: a later answer replaces the days it asked for, and the stored
answers stay as they are. A slice stops between two calls (at its end time, when a weekly job's
window begins, on a stop signal, at a cap) with every call made so far written, and the next
slice starts where it stopped. It refuses to run on Mondays from 10:30 to 13:00 and Tuesdays
from 10:00 to 13:00 Central (the weekly jobs that call Wikimedia), and while another
newsattention command holds the command lock. `newsattention refetch status` gives the counts.

Once a refetch call is stored, `weekly next-version` and `release build` refuse every version
under the refetch's release (0.3.0 for the bot-detection re-run): the next version is built by
hand, so that no weekly patch version mixes days read again with days read before. Building
0.3.0 is allowed, and the weekly versions go on from it.

This refetch ran from 14 to 16 December 2026 in six slices (120,247 calls, at most 120 a minute,
no HTTP 429), and version 0.3.0 carries it. What it changed is in [corrections](corrections.md).

## Versions and where they go
| Where | Cadence | What |
|---|---|---|
| Hugging Face | weekly (patch versions 0.2.1, 0.2.2, ..., then 0.3.1 and on) | a pull request the maintainer merges; not tagged |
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
