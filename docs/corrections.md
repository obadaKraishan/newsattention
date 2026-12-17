# Corrections and removals

Anyone can ask for a correction or a removal through the repository's issue forms: **Correction**
(a wrong link, count, measure, country status or page move) and **Removal request** (an event or
an article that should not be listed). Each request is answered within 14 days.

## What happens to a correction
1. The maintainer labels the issue `correction` and checks the claim against the sources.
2. A fault in the code is fixed with a test that fails without the fix; the next version is
   rebuilt with it, and the CHANGELOG names the issue.
3. The wording of an event is the portal's own. It is corrected on Wikipedia, and the next
   re-read of that day (after 7 and after 30 days) brings the change in. NewsAttention never
   edits an event's text.
4. Counts are never edited by hand. A count that differs from the source is a fault in the code
   or a later change at the source; either way the fix comes through a rebuild.

## What happens to a removal
1. The maintainer labels the issue `removal` and decides within 14 days, saying why in the
   issue.
2. If the request is accepted, one line goes into `data/removals.csv`:

   | Column | Meaning |
   |---|---|
   | `kind` | `event` (an event id), `item` (a Wikidata id) or `page` (an English page id) |
   | `id` | the event id, the Wikidata id (like `Q42`) or the page id (a whole number) |
   | `received` | the day the request arrived (YYYY-MM-DD) |
   | `issue` | the issue's number, or empty |
   | `reason` | `privacy`, `copyright`, `error` or `other` |

   The list holds identifiers only, never the reason's details or anyone's name.
3. Every release build reads the list and leaves out every row it names: an event takes its
   links, views and measures with it; an item or a page takes every row of that article. An
   article with a Wikidata item is listed by both its item and its page id.
4. `release check` fails if a row the list names is still in a pack, and the manifest records
   how many entries the list had and how many rows each table lost.
5. The next version is uploaded without those rows. Earlier versions stay in the dataset's file
   history; the issue says so.

`newsattention release build` reads `data/removals.csv` by default (`--removals` names
another file). The file starts with its header only.

## Corrections made
Corrections of values that released versions held, oldest first. Each is written once in the code
(`release.CORRECTIONS`). From version 0.3.0 on, a version's card lists every correction up to it
in its section "Corrections", its `manifest.json` names the ones it carries, and `release check`
fails when either does not. The first one below was made before the list existed, so the card
names it from 0.3.1 on. Use the latest version; earlier ones stay in the dataset's file
history, to reproduce past work.

| Version | Correction | Held by | What changed | Counts |
|---|---|---|---|---|
| 0.2.2 | 2026-11-30 read as a day without views: 0.2.1 was built before the Analytics API had published that day | 0.2.1 | 660 series ended on the day with no views; 2,403 `attention` rows and the 2,403 `attention_summary` rows of the same 386 events, 1,449 of them with a half-life that ends on it; the start-here summaries of 62 events | [corrections-0.2.2.json](corrections-0.2.2.json) |
| 0.3.0 | Wikimedia's re-run of its bot detection, 2026-06-20 to 2026-10-27: the daily views by article were read again after Wikimedia replaced them | 0.1.0, 0.2.0, 0.2.1, 0.2.2, 0.2.3 | 7,941,046 daily counts of 112,597 series (the total over those days 0.2% higher); 2,030,917 `attention` and 85,973 `attention_summary` rows, for events from 2026-06-07 to 2026-11-24 | [corrections-0.3.0.json](corrections-0.3.0.json) |
| 0.3.0 | Views under an old title counted twice, where a renamed article's old title had been asked twice for the same days | 0.1.0, 0.2.0, 0.2.1, 0.2.2, 0.2.3 | 607 daily counts of 478 English series, all lower (36,304,090 views; in 0.1.0, 605 counts of 477 series); 3,043 `attention` and 973 `attention_summary` rows | [corrections-0.3.0.json](corrections-0.3.0.json) |

Version 0.3.0 holds the same days as version 0.2.3 (events and views through 2026-12-13), so
every difference between the two is one of these corrections. `events`, `event_pages`, `pages`,
`series`, `views_dp` and `country_status` are the same in both, row for row.
