# Method

**The measures in section 2 are accepted. The roles of linked pages (section 4) are left out
of the first release (0.1.0): rule version 1 scored below its target, and section 4 records
it and its validation as they came out.** Numbers marked "prototype" come from a 28-day sample
(portal days 2026-10-16 to 2026-11-12); numbers marked "version 1" come from the backfill from
2023-02-06.

## 1. Units
- **Event:** one bullet on an English Current Events Portal day page that reports something
  that happened, under one of the portal's headings ("Armed conflicts and attacks", "Politics
  and elections" and so on). A bullet that has sub-bullets and cites no source is a *story
  heading* (for example a link to an ongoing war), not an event; its links are kept as the
  event's *story links*. Each event keeps the page name and the revision id it was read from.
- **Event page:** one article an event links to, after redirects, with its page id and its
  Wikidata id. Links in the event's own text come first (in reading order), then the story
  links, nearest heading first. The role of each page (the event's own article, or a general
  page such as a country, a party or a war) is decided by a rule (section 4).
- **Day:** a UTC calendar day, as used by both Wikimedia sources. The event day is the portal
  page's date, which is the date the editors file the event under (usually the day it
  happened, sometimes the day it was reported).
- **Language** (exact counts): daily views of the page in one language edition, from the
  Analytics API, all access methods, human readers only (`agent=user`).
- **Country** (noisy counts): daily views of the page in one language edition from one country,
  from Wikimedia's differentially private files.

An item is followed across languages through its Wikidata id: the English page of an event and
its German page are the same item in two languages.

## 2. Measures
All language measures are computed per event, item and language edition, from Analytics API
counts (exact). The country measure is computed per event, item, language and country, from
Wikimedia's differentially private counts as published.

| Measure | Definition | Notes |
|---|---|---|
| Baseline | Median daily views over days -28 to -1 | All 28 days needed (four full weeks, so weekdays balance). The series start 28 days before 2023-02-06, so every version 1 event has a full baseline window |
| Lift | Views on a day divided by the baseline | Only when the baseline is at least 10 views a day (the floor); below it a handful of views gives absurd ratios (the prototype had lifts up to 234,024) |
| Excess views | Sum over days 0 to 7, and 0 to 28, of (views minus baseline) | Empty when the data end before day 7 or day 28 |
| Peak day | The day from 0 to 28 with the most views (the earliest on ties) | Days since the event |
| Half-life | Days from the peak until views first fall below half the peak | Censored (empty, with `half_life_censored`) when that has not happened by day 28 or by the last day with data |
| Breadth (countries) | Countries with a published row for the item on day 0, in any language | A lower bound, see the limits |
| Breadth (languages) | Language editions (of those fetched) with a lift of 2 or more on day 0 or day 1 | Only languages where the article exists and has a baseline of 10 or more |
| `country_status` | See below | Never treats a missing row as zero |

**`country_status`**, for each event, item, language and country that has at least one
published row from day -28 to day 1:

| Status | Rule |
|---|---|
| `tracked` | A published row on at least 21 of the 28 baseline days. The lift on day 0 uses the median of the published baseline days only, and the number of those days is reported |
| `appeared` | Published on day 0 or day 1, and on at most 2 of the 28 baseline days |
| `not_published` | No row on day 0 or day 1, and both days have a country file (and not tracked) |
| `unclear` | Everything else (published on day 0 or 1 and on 3 to 20 baseline days) |
| `insufficient_files` | Fewer than 21 of the baseline days, or neither day 0 nor day 1, have a country file at all; or neither day has a row and one of them has no file. The status cannot be decided |

`appeared` means that the country's count **rose above the publication threshold**, not that it
started from nothing: below the threshold the count is unknown, not zero. A `tracked` country
without a row on day 0 has no lift. Rows are never filled in, and the noise is never removed.
`insufficient_files` covers Wikimedia's own missing days (an empty file, the start of the data);
it was added to the accepted four statuses so that a missing *file* is not read as a missing
*row*. Each row also counts its `older_method_days`: days in the window whose rows came from
Wikimedia's older method (United States rows until 2023-09-19, and seven rebuilt days in 2023).

**Limits under noise and thresholds (country measures).**
- Each country count has Gaussian noise added. For lower-risk countries 95% of counts are
  within about 36 views of the true value; for medium and higher-risk countries within about
  177 and 353 views (Wikimedia's README).
- A row is published only above 90 views (lower risk), 550 (medium) or 1,000 (higher), and only
  for pages with more than 150 views worldwide that day. Countries classed "not published" never
  appear. **A missing row means "below the threshold or not published", never zero.**
- Some rows come from Wikimedia's older method (threshold 450, Laplace noise): all United
  States rows from 2023-02-06 to 2023-09-19 and every row on the seven rebuilt days of 2023.
- Only the first 10 page views per browser and day are counted, so country counts are lower
  than the Analytics API's totals and the two must not be added or compared directly.
- Breadth depends on country size and on how much each country reads Wikipedia: a large country
  passes the threshold for many more pages. Breadth should be compared within a country over
  time or against a country's own typical breadth, not raw across countries.

**Limits of the language measures.**
- The Analytics API counts views of a page under its title; views of redirects to it are not
  included. For English pages that moved inside the span, the old titles are fetched too and
  the series are joined at the move dates (the day of a move adds both titles); joined series
  are flagged. After a move, an old title that now redirects to the same page is fetched for
  the days after the move too, and its views (readers who arrive through the old title) are
  added. An old title that became another article, a disambiguation page or nothing is left
  out, since its later views are not this page's. Moves in other language editions are not
  followed yet.
- Each series has a first and a last day fetched (the `series` table). After the backfill,
  `daily` extends the English series of an event's links at 7 and 28 days; other language
  editions keep the backfill's last day. The measures stop at a series' last day and never
  read an unfetched day as zero.
- A page created on or just before the event day has no baseline; its lift is undefined and
  its views are the signal (this is also what marks it as the event's own article).
- An earlier event about the same page inside the 28-day window raises the baseline; the
  median limits this but does not remove it.

**Days read again (version 0.3.0).** Wikimedia changes past counts when it improves its
detection of automated traffic. In November 2026 it ran that detection again over 2026-06-20 to
2026-10-27 in the per-article counts (Wikimedia's task
[T442233](https://phabricator.wikimedia.org/T442233)), and loaded the new counts in date order
over several days, while this dataset was first being filled.
- **What was affected.** A series fetched on 13 or 14 November 2026 held new counts up to a day
  in July and older counts from there to 27 October. Nothing outside those days differed: in a
  sample of 400 series asked again on 8 December 2026, all 12,000 days before 20 June and all
  6,680 days after 27 October were equal.
- **What was read again.** Every stored day of the window that came from a call made before
  2026-11-23 15:23 UTC, when the new counts were complete: 120,247 calls from 2026-12-14 22:56 to
  2026-12-16 08:49 UTC, one for each series under its current title (112,618), its old titles
  (834) and the titles that redirect to it (6,795). 120,172 had views and 75 had none; no call
  was left unanswered. Each answer replaces the days it asked for. The first answers stay in the
  store. On all 48,220 days that the sample and the new calls share, the two agree.
- **What changed.** 7,941,046 daily counts in 112,597 of 113,728 series, 4,613,665 lower and
  3,327,381 higher; the total over the window rose by 0.2%. Days with few views move most, in
  relative terms: new divided by old is between 0.78 and 1.10 for the middle 80% of the changed
  days, and between 0.95 and 1.05 where the old count was 100 or more. In the measures, the
  middle 80% of the changed day-0 lifts move by a factor of 0.95 to 1.07, and of the changed
  baselines by 0.89 to 1.04. The half-life is the least stable: it is a whole number of days,
  and 10,503 of the 609,725 rows change it.
- **Old titles.** The calls through old titles also showed a fault in how the tables added them:
  two calls through the same old title over the same days were summed. From 0.3.0 the later call
  replaces the earlier one, so each view is counted once (478 English series, 607 days, mostly
  the day of a move).
- **The numbers in this document** that are marked "version 1" come from the first build and
  were not computed again. Both corrections are logged, with their counts, in
  [corrections](corrections.md).

**Version 1 in numbers** (portal days 2023-02-06 to 2026-11-12, built 2026-11-14; the
`country_status` shares and the joined series are from the later rebuild with the first
daily day, 2026-11-13).
- **Lift.** Of 128,350 English event pages, 10,334 (8%) have a baseline under the floor of 10
  views and no lift. For the others the lift on day 0 has a median of 1.2 (10th to 90th
  percentile 0.85 to 11.2); 30% reach 2 or more and 17% reach 5 or more. Taking each event's
  highest lift on day 0 or day 1 over its English links (0 when none has a baseline), the
  median is 6.9, and 17,393 of the 21,814 events with an English link reach 2 or more.
- **Peak and half-life.** 30,144 English event pages peak on day 0 and 29,234 on day 1. The
  half-life has a median of 2 days (90th percentile 9) where it is observed, and is censored
  for 33% of event pages (no fall below half the peak by day 28 or by the last day of data).
- **Breadth.** On day 0, the event's link that reaches the most countries has a published row
  in a median of 27 countries (10th to 90th percentile 8 to 58); 21,640 of the 21,821 events
  have at least one such row.
- **`country_status`** (3,953,727 rows): `not_published` 38.4%, `tracked` 26.3%, `appeared`
  17.4%, `unclear` 17.1%, `insufficient_files` 0.9%. For English pages created three days
  before the event or later, 84.7% of rows are `appeared` and 0.02% `tracked`, as the
  definition intends. `insufficient_files` covers the events before 2023-02-27, when fewer than
  21 baseline days have a country file, and the days next to a missing file (below). A `tracked` row has a day-0 lift with a
  median of 1.01 (10th to 90th percentile 0.69 to 2.11).
- **A day without a file.** When neither day 0 nor day 1 has a row and one of them has no
  country file (the empty file of 2026-11-08, or the newest day, whose next file is not read
  yet), the status is `insufficient_files`, not `not_published`: 3,021 rows of the events of
  2026-11-07, 2026-11-08 and 2026-11-12 in the backfill.
- **Joined series.** 4,942 English series are joined across the titles of a moved page. Of
  8,909 old titles, 6,858 now redirect to their page, and their views after the move are added
  (7,116 calls); 349 lead elsewhere and 332 no longer exist, so they are left out. At each move
  date with at least 10 views a day on one side (10,142 dates), views over the 7 days after the
  move were compared with the 7 days before; pages that did not move change by a factor of 5 or
  more on the same dates 0.9% of the time. 6,816 move dates (67%) show no such jump. Most jumps
  have a plain cause: the page was created in the 14 days before the move (2,229) or moved into
  the articles from a draft (384), so there was no article before. Views fell after the move at
  124 dates, down from 287 before the redirect views were added; most of the rest lead through
  an old title that is now another page. Views rose at 287 dates: a page that takes over a
  title that was already a redirect to it gains that title's readers, whose earlier views are
  not counted.

## 3. What page views do and do not measure
Page views measure **information seeking on Wikipedia**: how many times people opened an
article. Research has used them as a measure of public attention and interest and has
validated them against other measures:

- News coverage is followed by more views and edits of the related articles (Geiß, Leidecker &
  Roessing, 2016, *New Media & Society*, doi:10.1177/1461444815600281), and collective attention
  to Zika in US states followed news exposure more than local case counts (Tizzoni et al., 2020,
  *PLOS Computational Biology*, doi:10.1371/journal.pcbi.1007633). Attention to COVID-19 on
  Wikipedia tracked media coverage in four countries (Gozzi et al., 2020, *Journal of Medical
  Internet Research*, doi:10.2196/21597).
- Views track other behavior: votes (Smith & Gustafson, 2017, *Public Opinion Quarterly*,
  doi:10.1093/poq/nfx007; Yasseri & Bright, 2016, *EPJ Data Science*,
  doi:10.1140/epjds/s13688-016-0083-3), influenza-like illness (McIver & Brownstein, 2014,
  *PLOS Computational Biology*, doi:10.1371/journal.pcbi.1003581; Generous et al., 2014,
  doi:10.1371/journal.pcbi.1003892) and box-office revenue (Mestyán, Yasseri & Kertész, 2013,
  *PLOS ONE*, doi:10.1371/journal.pone.0071226).
- Current events renew attention to older, related articles, a measurable form of collective
  memory (García-Gavilanes et al., 2017, *Science Advances*, doi:10.1126/sciadv.1602368), and
  topics of attention around portal events can be traced through views and links
  (Gildersleve, Lambiotte & Yasseri, 2023, *Journal of Computational Social Science*,
  doi:10.1007/s42001-023-00215-w).
- The differentially private country files have been used to measure country-level interest
  in a topic (Meier, 2024, WebSci '24, doi:10.1145/3614419.3644007).

The references were confirmed against their DOI records on 2026-11-13; the one-line summaries
are to be checked against the full texts before any publication.

Page views do **not** measure attention outside Wikipedia (television, social media, news
sites), agreement or emotion, or who the readers are. Wikipedia's reach differs by country,
language, age and access to the internet, so a low count can mean little interest or little
use of Wikipedia. Bots that pass as human readers are filtered by Wikimedia's heuristics but
not perfectly.

## 4. The role of each linked page (version 1, left out of release 0.1.0)
Most links point to general pages. Every linked page of every event gets one role, by a rule
that reads only stored signals (no model), with a confidence:

- `event`: the article about this specific happening (at most one per event);
- `story`: an article about the larger ongoing story the event is one development of;
- `context`: anything else, such as a country, a person, an organization or a general topic.

**Signals**, for one event and one linked page:

| Signal | Meaning |
|---|---|
| new | The page was created in the 14 days before the event or later, or moved into the articles (from a draft) within 14 days of the event |
| event class / context class | The page's Wikidata "instance of" class, judged by the head word of the class's English label: "mass shooting" (shooting) names a happening, "city in Fakeland" (city) names a place. The item's own classes decide; when none of their head words is known, their superclasses decide, then the superclasses of those. A happening wins a tie |
| year | The title holds the event's year (or a season such as 2025-26 that spans it) |
| words | The title shares a word of four letters or more with the event's text, and has more than that word |
| jump | Views on day 0 or day 1 at least 5 times the baseline; or, without a baseline of 10 views, a peak of at least 500 views by day 3 |
| in text | The event's own text links the page, not a story heading above it |

**The rule** (version 1, `newsattention.roles`):

1. A page with a context class is `context`.
2. The `event` page, at most one, is chosen among candidates. A page that the event's text
   links is a candidate when it is new, or has the event's year and a jump together with an
   event class or shared words. The nearest story heading is a candidate when it is new, shares
   words and has the year, or has an event class, the year, shared words and a jump: the portal
   often lists an event under its own article. The candidate with the most signals wins (new
   counts twice), then a link in the text over the heading, then the earlier link.
3. Every other page that a story heading links, or that has an event class and is not new, is
   `story`. The event's main story is the one under the nearest heading; a timeline or a list
   comes last.
4. The rest is `context`.

**Confidence** counts the signals that agree with the role. For `event`: new (counted twice),
event class, year, words and jump; 4 or more is `high`, 3 `medium`, fewer `low`. For `story`:
a story heading, the nearest heading, an event class, and a page older than 30 days; 3 or more
`high`, 2 `medium`, fewer `low`. For `context`: a context class is `high`, an old page without
an event class `medium`, anything else `low`.

The S1 prototype's reading check (30 events) found that most links are general pages, that
story articles with a year in the title also jump, that renamed pages look new, and that new
articles about people or companies are not the event. Version 1 answers these with the story
heading, the moves into the articles, and the Wikidata class.

**Validation.** A seeded sample of 150 events was checked by hand by the maintainer, blind to
the rule, against two questions: which link is the article about the event itself (Q1), and
which is the article about the larger story (Q2). The rule was fixed before the sample was
drawn and was not changed on the sampled events.

- **Frame.** The 21,795 events from 2023-02-06 to 2026-11-12 that link at least one page,
  minus the 20 events read while the rule was being written.
- **Strata.** Eight: the event's year, and whether rule version 1 finds an `event` page for it
  (16.2% of the frame do). The sample takes 37 or 38 events per year and, over the four years,
  75 from each side, drawn at random within each stratum (seed 20261114). The sheets list them
  in random order.
- **Weights.** Each sampled event records its stratum and its chance of being drawn (the
  stratum's draws divided by its size, from 1 in 37 to 1 in 320). Estimates over all events
  weight each answer by the inverse of that chance. The strata only set the chances, so any
  later rule is scored against the same answers with the same weights.
- **Precision.** At an accuracy of 90%, the weighted estimate over all events is within about
  ±5 points at 90% confidence (±6 at 95%; the unequal weights make the sample worth about 99
  events drawn at random). Each half (75 events) alone is within about ±6 points at 90%.
- **Without the Wikidata classes.** The sample was drawn, and version 1 was scored, without
  the class signals: Wikidata reported more lag than the 5 seconds a polite client accepts at
  every try (62 tries over 24 hours on 2026-11-14 and 15, and 6 over 3 hours on 2026-11-17, at
  6 to 49 seconds), so no class was fetched. The variant with classes is the same frozen code,
  to be run when the classes are in and scored against the same answers with the same weights.
- **Development checks.** Before the freeze the rule was read against 40 random events outside
  the sample: 20 while it was written, and 20 more drawn later (seed 2026111704). The second
  reading found errors in both directions around the nearest story heading (a heading taken
  for the story that is the event's own article, and the reverse) and no single signal that
  separated them on those 40 events, so the rule was not changed.
- **Freeze.** Version 1 was frozen on 2026-11-17 at 19:39:49 UTC, before any answer was read:
  `roles.py` with SHA-256 `a5109464712a6c79324fe1125f6ef933a1b7afceeba03abf3cf09410e32f7ac8`.
  The scoring command refuses an answer key made from any other `roles.py`. With the roles left
  out of the first release (below), the three sheets are now a development set, and a later
  version needs a new sample.

**Scores of version 1 without classes** (weighted over the frame; 90% intervals from a
stratified bootstrap of 10,000 resamples, seed 20261117; target 90%):

| | Q1: the event's own article | Q2: the larger story |
|---|---|---|
| Right, all events | **82.2%** (77.2 to 86.8) | **71.2%** (63.9 to 78.2) |
| Right, events where the rule finds an `event` page | 36.0% (27.3 to 45.1) | 47.8% (38.6 to 57.2) |
| Right, the other events | 91.1% (85.5 to 96.2) | 75.7% (67.2 to 83.8) |
| By year, 2023 / 2024 / 2025 / 2026 | 83.4 / 73.3 / 86.2 / 85.3 | 76.4 / 61.5 / 80.7 / 67.8 |
| Rule names a link, the hand answer is none | 9.9% of events | 17.2% |
| The hand answer names a link, the rule none | 7.4% | 2.4% |
| Both name a link, different ones | 0.4% | 9.3% |
| Precision of the rule's link (ratio estimate) | 36.0% (27.1 to 45.0) | 58.9% (48.6 to 68.8) |
| Recall of the hand answer's link | 42.7% (29.7 to 63.1) | 76.5% (68.4 to 83.4) |

Both questions right together: 68.5% (61.2 to 75.4). Neither question meets the target: both
intervals lie wholly below 90%. The hand answers name an own article for 37 of the 150 events,
about 14% of all events once weighted, so answering "none" every time would be right for 86.4%
(81.6 to 90.7) on Q1, more than the rule; for Q2 it would be right for 50.5%.

By the rule's confidence, the rule's `event` page is right for 37% of events where it is
`high` (58 events), 31% where `medium` (15) and 1 of 2 where `low`; its "none" is right for 91%.
Its main story is right for 58% where `high`, 68% where `medium` and 16% where `low`; its "none"
for 93%. So the confidence does not yet track how often the role is right. The maintainer added
a note to 73 of the 150 events.

**What version 1 gets wrong.**
- Q1: the rule takes a recent article about a happening that lasts days or weeks (protests,
  floods, a battle, a crisis, a state visit, a strike) for the event's own article, where the
  reviewer keeps Q1 for that day's single happening and reads such an article as the larger
  story (30 events). New articles about people, organizations or works linked from the text are
  most of the rest. Of the rule's `event` pages that are the nearest heading, 13 of 22 created
  on the event day or later were right, against 5 of 21 created 1 to 14 days before.
- The rule misses the event's own article mainly for scheduled events (elections, a referendum,
  an inauguration) whose article is the nearest heading and existed long before (6 of 7). For
  Q2 it also takes general-topic headings (relations between two countries, human rights or
  immigration in a country) for the larger story, where the reviewer sees background (9 events).

**A recheck copy** of 30 sampled events (seed 20261117; 3 or 4 from each stratum, chosen
without looking at any answer) is kept blind for a second pass by the same reader, on or after
2026-11-24, to measure how often two passes agree.

**The recheck, scored once (2026-11-30).** The maintainer answered the copy on 2026-11-24,
6.88 days after the first sheets were last saved (the workbooks' own saved times).
`newsattention review-recheck-score` matched the 30 events with their first answers by event
id, through the sample design and the recheck key, and read only the answer cells and whether a
note exists.

| | Q1: the event's own article | Q2: the larger story |
|---|---|---|
| The same page both times, or none both times | 27 of 30, **90.0%** (Wilson 95%: 74.4 to 96.5) | 25 of 30, **83.3%** (66.4 to 92.7) |
| Krippendorff's alpha, nominal (the event's pages and "none") | **0.79** (bootstrap 95%: 0.50 to 1.00) | **0.79** (0.62 to 0.94) |
| "A page" against "none": agreement | 27 of 30, 90.0% (74.4 to 96.5) | 30 of 30, 100% (88.6 to 100) |
| "A page" against "none": alpha | 0.76 (0.44 to 1.00) | 1.00 |
| Agreement weighted by the sample design (the recheck measures consistency, not a share of the frame) | 86.1% | 80.0% |

The alpha intervals come from 10,000 resamples of the 30 events (seed 20261130); no resample
was undefined. All three Q1 differences are "none" on the first pass and a page on the second.
All five Q2 differences name two different pages, so the two passes always agree on whether an
event has a larger story at all.

Beside rule version 1: on Q1 the rule scored 82.2% against the first pass, and answering "none"
every time 86.4%. Two passes of the same reader agree on 90% of events (86.1% weighted), which
bounds how well any rule can be scored against this reader: a rule cannot be expected to agree
with one pass much more often than the two passes agree with each other.

The limit: before the recheck was coded, the report of the scoring session listed the events
where the rule and the reader differed, by sheet number and category. The recheck copy has new
numbers and a new order, and the maintainer did not read that table before coding. The recheck
gates nothing: the roles stay out of the release.

**Against answering "none" every time.** A rule that names no page for any event is a fair
baseline here, because most events have no article of their own:

| | Q1: the event's own article | Q2: the larger story |
|---|---|---|
| Version 1 right, all events | 82.2% | 71.2% |
| "None" every time right | 86.4% | 50.5% |
| Precision (when the rule names a page, it is the reviewer's) | 36% | 59% |
| Recall (of the reviewer's pages, the rule names) | 43% | 77% |

Precision and recall are weighted like the scores (ratio estimates over the frame): the rule
named an own article for 75 sampled events and was right for 28; the reviewer named one for 37,
of which the rule found 28. For the larger story, 46 of the rule's 91 and of the reviewer's 85
agree.

**Decision (2026-11-23): the roles are left out of the first release.** `role` and
`role_confidence` are not in release 0.1.0. The signals a user can apply stay in: `in_text`
(the event's own text links the page), `story_level` (the story heading above it), the
creation estimate and the moves (`pages`). The three sheets are now a development set: a later
rule is developed against them, with or without the Wikidata classes, and released only after
it passes on a new hand-checked sample.

## 5. Known gaps
- **Events with no article.** Some events link only to general pages; their attention is only
  visible through those pages, which also gather views for other reasons.
- **Countries Wikimedia does not publish.** Countries classed "not published" on Wikimedia's
  Country and Territory Protection List never appear, and medium and higher-risk countries
  appear only from 2024-02-15. The United States is missing from 2023-02-06 to 2023-09-19, seven
  days in 2023 were rebuilt with an older method, and single days can be missing (the file for
  2026-11-08 was empty when read on 2026-11-13).
- **The editors' selection.** The portal is written by volunteers. Its choice of events, of
  categories and of links reflects their attention, and it leans toward English-language news.
  NewsAttention measures attention to the events the portal lists, not to all news.
- **Late edits.** Editors keep adding and rewording events for days after a date: when the
  prototype read the pages on 2026-11-13, the pages for 2026-11-11 and 2026-11-12 had been
  edited that same day, and the page for 2026-11-12 held 14 events against a median of 17.5.
  Edits also come much later: of the 21 day pages that were at least seven days old, 12 had
  been edited seven or more days after their day ended (the latest 23 days after; the edits may
  be small). Each day is therefore read again after 7 days and after 30 days; each re-read
  replaces the earlier one, and the number of events added, removed or changed is logged.
  An event keeps its id across edits when its first cited source is unchanged. An event whose
  id changes is logged as one event removed and one added: the log holds no separate count of
  id changes, only its upper bound (the smaller of the two counts).
- **Different counting rules.** Country counts (first 10 views per browser per day, human
  filter tightened on 2023-05-25) and language counts (all human views) are kept in separate
  columns and never mixed.
