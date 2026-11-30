"""The easy-access layer: plain files beside the Parquet tables, for readers who do not use
Parquet.

Every version from 0.2.0 holds, on top of its Parquet files (which stay the full release, and
the only files the card's configurations point at):

- ``00_start_here_events.csv``: one row per event, the ``events`` columns, the address of the
  revision read (credit), and per-event summaries taken from existing measures only (the
  event's links, linked items and English links; the highest day-0 and day-1 lift over its
  English links with that link's order, peak day and half-life; the most countries on day 0 and
  the most languages with a lift of 2 over its English links). CC BY-SA 4.0 as a whole, because
  it holds the event text;
- ``00_start_here_events.xlsx``: the same rows in a workbook, with a Read me sheet (what it is,
  the license and the credit, how to cite) and a Fields sheet;
- ``codebook.csv``: every column of every table and of the start-here file, with its table,
  type, meaning, allowed values and license;
- gzipped CSV files of the tables (from 0.2.1): ``csv/<table>/<table>-YYYY.csv.gz``, one per
  year of the event's date, for the tables keyed by an event (:data:`YEARLY`), so a new version
  replaces only the current year's files; ``csv/pages.csv.gz`` and ``csv/series.csv.gz``, one
  file each; ``views_api`` and ``views_dp`` stay Parquet only (:data:`PARQUET_ONLY`). Version
  0.2.0 had one file per table, ``csv/<table>.csv.gz``.

The Kaggle mirror carries the start-here files and the codebook as they are, and each table as
one plain ``<table>.csv`` (the yearly files joined, the header once; Kaggle unpacks a gzipped
file on upload) when that CSV is at most about 500 MB.

**Cells.** Yes and no are 1 and 0; a list's items are joined with ``"; "`` and an empty list is
an empty cell; dates are ``YYYY-MM-DD`` and times ISO 8601 in UTC; numbers are written with the
fewest digits that read back as the same value; an empty cell has no value.

**The same rows give the same bytes.** The rows are sorted (:data:`SORT_KEYS`), the gzip level
is fixed and the gzip header holds no time. A file whose content is the same as in the previous
version's pack is carried over byte for byte, so a different zlib cannot change it either.

:func:`build` writes the files and returns their manifest entries; :func:`problems` checks them
against the pack's Parquet files, so a CSV can never say what its table does not.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import re
import shutil
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from newsattention import citation, workbook

START_HERE = "00_start_here_events.csv"
START_HERE_XLSX = "00_start_here_events.xlsx"
#: The start-here file's name in the codebook's ``table`` column.
START_HERE_TABLE = "00_start_here_events"
CODEBOOK = "codebook.csv"
CSV_DIR = "csv"
#: The first version that carries the layer; the release check fails on a later one without it.
FIRST_VERSION = (0, 2, 0)
#: No gzipped CSV file may pass this size (the build stops); on Kaggle, a table's plain CSV
#: past it is left out.
CSV_MAX_BYTES = 500_000_000
#: The tables keyed by an event's date: one gzipped CSV file per year of that date.
YEARLY = ("events", "event_pages", "attention", "attention_summary", "country_status")
#: Where each yearly table's year is read: a date column, or the event id (``YYYY-MM-DD-...``).
YEAR_OF = {
    "events": "date",
    "event_pages": "event_id",
    "attention": "event_date",
    "attention_summary": "event_date",
    "country_status": "event_date",
}
#: The tables that come as Parquet only, and why (version 0.2.0 measured it: as one gzipped CSV
#: file, views_api passed 500 MB after 113 million of its 142 million rows, views_dp after 42
#: million of 59 million).
PARQUET_ONLY = {
    "views_api": "keyed by the day of the views; over 500 MB as one gzipped CSV file",
    "views_dp": "keyed by the day of the views; over 500 MB as one gzipped CSV file",
}
#: The order of each table's CSV rows. The sort is stable, so rows that tie keep the build's
#: order: a day's events stay in the portal's order.
SORT_KEYS: dict[str, tuple[str, ...]] = {
    "events": ("date",),
    "event_pages": ("event_id", "link_order"),
    "pages": ("page_id",),
    "series": ("qid", "page_id", "project"),
    "attention": ("event_date", "event_id"),
    "attention_summary": ("event_date", "event_id"),
    "country_status": ("event_date", "event_id"),
}
#: The layout of the table CSV files a manifest records (0.2.0's had none: one per table).
CSV_LAYOUT = "yearly"
LIST_JOIN = "; "
GZIP_LEVEL = 9
BATCH = 65_536
EN = "en.wikipedia"
REVISION_URL = "https://en.wikipedia.org/w/index.php?oldid="
CC0 = "CC0-1.0"
CC_BY_SA = "CC-BY-SA-4.0"
LICENSE_WORDS = {CC0: "CC0 1.0", CC_BY_SA: "CC BY-SA 4.0"}
CODEBOOK_HEADER = ("table", "column", "type", "meaning", "allowed_values", "license")
READ_ME_SHEET, EVENTS_SHEET, FIELDS_SHEET = "Read me", "Events", "Fields"
WRITE = pacsv.WriteOptions(include_header=True, quoting_style="needed")
KAGGLE_INPUT = "/kaggle/input/newsattention"

#: The per-event summaries of the start-here file, after the ``events`` columns.
SUMMARY_FIELDS: tuple[tuple[str, pa.DataType], ...] = (
    ("revision_url", pa.string()),
    ("links", pa.int32()),
    ("linked_items", pa.int32()),
    ("english_links", pa.int32()),
    ("max_lift_day0", pa.float64()),
    ("max_lift_day0_link_order", pa.int16()),
    ("max_lift_day0_peak_day", pa.int16()),
    ("max_lift_day0_half_life_days", pa.int16()),
    ("max_lift_day1", pa.float64()),
    ("max_lift_day1_link_order", pa.int16()),
    ("max_lift_day1_peak_day", pa.int16()),
    ("max_lift_day1_half_life_days", pa.int16()),
    ("max_countries_day0", pa.int32()),
    ("max_languages_lift2", pa.int16()),
)

_HALF_LIFE_NOTE = (
    "; empty when that link's half-life is censored (its views had not fallen below half the "
    "peak by day 28 or by the last day with data)"
)
#: What each column of the start-here file beyond ``events`` holds (the codebook's words).
SUMMARY_MEANINGS = {
    "revision_url": "The address of the portal revision the event was read from "
    f"({REVISION_URL} followed by revision_id); its page history lists the authors to credit.",
    "links": "The event's links: rows of event_pages for this event (its text's links and its "
    "story headings' links), red links to an article that does not exist included.",
    "linked_items": "The distinct Wikidata items among the event's links.",
    "english_links": "The event's links to an existing English article; each has one row for "
    "English Wikipedia (en.wikipedia) in attention_summary. The maxima below are taken over "
    "these links.",
    "max_lift_day0": "The highest lift_day0 (attention_summary) over the event's English links; "
    "empty when none of them has a day-0 lift (a baseline under 10 views a day, or no data).",
    "max_lift_day0_link_order": "The link_order (event_pages) of the link with the highest "
    "lift_day0; on a tie, the lower link_order.",
    "max_lift_day0_peak_day": "That link's peak_day (attention_summary).",
    "max_lift_day0_half_life_days": "That link's half_life_days (attention_summary)"
    + _HALF_LIFE_NOTE
    + ".",
    "max_lift_day1": "The highest lift_day1 (attention_summary) over the event's English links; "
    "empty when none of them has a day-1 lift.",
    "max_lift_day1_link_order": "The link_order (event_pages) of the link with the highest "
    "lift_day1; on a tie, the lower link_order.",
    "max_lift_day1_peak_day": "That link's peak_day (attention_summary).",
    "max_lift_day1_half_life_days": "That link's half_life_days (attention_summary)"
    + _HALF_LIFE_NOTE
    + ".",
    "max_countries_day0": "The most countries_day0 (attention_summary) over the event's English "
    "links: the countries with a published row for a linked item on day 0, in any language (a "
    "lower bound); empty when the event has no English link.",
    "max_languages_lift2": "The most languages_lift2 (attention_summary) over the event's "
    "English links: the language editions (of those fetched) with a lift of 2 or more on day 0 "
    "or day 1; empty when the event has no English link.",
}

_ID = "The event's id: its date and 8 hexadecimal characters; it joins the event tables."
_QID = "The Wikidata item; empty for an English article that has no item."
_PROJECT = "The language edition, such as en.wikipedia or de.wikipedia."
_NOPAGE = "The English page id of an article with no Wikidata item; empty otherwise."
_EVENT_DATE = "The event's day (day 0)."
_JOINED = (
    "1 when the series adds the views of a moved page's older titles at the move dates, 0 if not."
)
#: What each column of each released table holds, by table and column.
MEANINGS: dict[str, dict[str, str]] = {
    "events": {
        "event_id": _ID,
        "date": "The portal day the event is listed under.",
        "category": "The portal heading the event is listed under.",
        "text": "The event's text, as plain text (wiki markup removed).",
        "portal_page": "The portal day page the event was read from (credit).",
        "revision_id": "The revision of the portal page that was read (credit).",
        "source_domains": "The web domains of the news sources the event cites.",
        "story_titles": "The articles linked from the story headings above the event, nearest "
        "first.",
        "depth": "The event's bullet depth on the portal page.",
        "retrieved_at": "When the portal page was read.",
    },
    "event_pages": {
        "event_id": _ID,
        "qid": "The linked article's Wikidata item; empty when the article has none or does not "
        "exist.",
        "project": "The linked article's language edition: en.wikipedia.",
        "page_id": "The English article's page id; empty when the linked article does not exist "
        "(a red link).",
        "page_title": "The English article's title, after redirects.",
        "link_order": "The link's place among the event's links, 1 first, in reading order.",
        "in_text": "1 when the event's own text links the article, 0 for a link from a story "
        "heading above it.",
        "story_level": "For a link from a story heading, how many headings up from the event "
        "(1 is the nearest); empty for a link in the text.",
    },
    "pages": {
        "page_id": "The English article's page id.",
        "qid": "Its Wikidata item; empty when it has none.",
        "title": "Its title (the latest, after any move).",
        "created_estimate": "Its estimated creation date: interpolated from its page id between "
        "articles whose first revision is known (the anchors).",
        "created_estimate_inside_anchors": "1 when the page id lies inside the anchors' range, 0 "
        "when the estimate is the nearest anchor's date.",
        "moves_in_span": "How many times the article moved (was renamed) inside the span.",
        "old_titles": "Its earlier titles inside the span, oldest first.",
        "move_dates": "The date of each move, in the order of old_titles.",
    },
    "views_api": {
        "date": "The day of the views.",
        "qid": _QID,
        "project": _PROJECT,
        "country": "Empty: all countries.",
        "views": "The day's views (all access methods, human readers), exact. Inside a "
        "series' fetched days (series), a day without a row had no views.",
        "source": "api: the Wikimedia Analytics API.",
        "noisy": "0: exact counts.",
        "joined": _JOINED,
        "page_id": _NOPAGE,
    },
    "series": {
        "qid": _QID,
        "page_id": _NOPAGE,
        "project": _PROJECT,
        "first_day": "The first day whose views were fetched.",
        "last_day": "The last day whose views were fetched; from first_day to last_day, a day "
        "without a row in views_api had no views.",
        "joined": _JOINED,
    },
    "views_dp": {
        "date": "The day of the views.",
        "qid": "The Wikidata item.",
        "project": _PROJECT,
        "country": "The country, as the two-letter code Wikimedia publishes.",
        "views": "Wikimedia's published, privacy-protected count for that country, used as "
        "published (noise added; only the first 10 views per browser and day). A missing row "
        "means below the threshold or not published, never zero.",
        "source": "dp: Wikimedia's differentially private country files.",
        "noisy": "1: noise was added to the count.",
        "joined": "0 (moves are followed in views_api only).",
        "page_id": "The page id of the published row (an item can have two pages in a language).",
    },
    "attention": {
        "event_id": _ID,
        "event_date": _EVENT_DATE,
        "qid": _QID,
        "page_id": _NOPAGE,
        "project": _PROJECT,
        "country": "Empty: all countries (country counts are in views_dp and country_status).",
        "date": "The day of the views.",
        "days_since_event": "Days after the event's day (0 is the event's day).",
        "views": "The day's views (exact, from views_api).",
        "baseline": "The median daily views over the 28 days before the event (all 28 needed).",
        "lift": "views divided by baseline; empty when the baseline is under 10 views a day.",
        "source": "api: the Wikimedia Analytics API.",
    },
    "attention_summary": {
        "event_id": _ID,
        "event_date": _EVENT_DATE,
        "qid": _QID,
        "page_id": _NOPAGE,
        "project": _PROJECT,
        "baseline": "The median daily views over the 28 days before the event (all 28 needed).",
        "views_day0": "The views on the event's day.",
        "lift_day0": "Day-0 views divided by the baseline; empty when the baseline is under 10 "
        "views a day.",
        "lift_day1": "Day-1 views divided by the baseline; empty when the baseline is under 10 "
        "views a day.",
        "excess_7": "The sum over days 0 to 7 of the views minus the baseline; empty when the "
        "data end before day 7.",
        "excess_28": "The sum over days 0 to 28 of the views minus the baseline; empty when the "
        "data end before day 28.",
        "peak_day": "The day from 0 to 28 with the most views (the earliest on a tie).",
        "peak_views": "The views on the peak day.",
        "half_life_days": "The days from the peak until the views first fall below half the "
        "peak; empty when censored.",
        "half_life_censored": "1 when the views had not fallen below half the peak by day 28 or "
        "by the last day with data, 0 if they had.",
        "observed_days": "The days from 0 to 28 that have data.",
        "joined": _JOINED,
        "countries_day0": "The countries with a published row for the item on day 0, in any "
        "language (a lower bound, because of Wikimedia's thresholds).",
        "languages_lift2": "The language editions (of those fetched) with a lift of 2 or more on "
        "day 0 or day 1.",
    },
    "country_status": {
        "event_id": _ID,
        "event_date": _EVENT_DATE,
        "qid": "The Wikidata item.",
        "project": _PROJECT,
        "country": "The country, as the two-letter code Wikimedia publishes.",
        "country_status": "What the country files allow for this event, item, language and "
        "country (see the card's Country counts and country_status).",
        "baseline_published_days": "Of the 28 days before the event, those with a published row.",
        "baseline_file_days": "Of the 28 days before the event, those with a country file.",
        "baseline_median": "The median published count over the days before the event that "
        "have a row; only for tracked rows (21 or more such days).",
        "views_day0": "The published count on the event's day; empty when no row was published.",
        "views_day1": "The published count on the day after; empty when no row was published.",
        "lift_day0": "views_day0 divided by baseline_median (tracked rows).",
        "older_method_days": "Days in the window whose rows came from Wikimedia's older method.",
    },
}
_BOOL = "1 (yes) or 0 (no); true or false in Parquet"
_DATE = "a date, YYYY-MM-DD"
_ID_VALUES = "YYYY-MM-DD-xxxxxxxx (8 hexadecimal characters)"
_QID_VALUES = "Q followed by digits, or empty"
_PROJECTS = "<language code>.wikipedia"
#: Allowed values, by column name, then by table and column where a table differs.
ALLOWED: dict[str, str] = {
    "event_id": _ID_VALUES,
    "qid": _QID_VALUES,
    "project": _PROJECTS,
    "country_status": "tracked, appeared, not_published, unclear, insufficient_files",
    "days_since_event": "0 to 28",
    "peak_day": "0 to 28",
    "half_life_days": "1 to 28, or empty",
    "observed_days": "0 to 29",
    "link_order": "1 or more",
    "story_level": "1 or more, or empty",
    "baseline_published_days": "0 to 28",
    "baseline_file_days": "0 to 28",
    "older_method_days": "0 to 30",
    "revision_url": f"{REVISION_URL}<revision_id>",
    "max_lift_day0_peak_day": "0 to 28, or empty",
    "max_lift_day1_peak_day": "0 to 28, or empty",
    "max_lift_day0_half_life_days": "1 to 28, or empty",
    "max_lift_day1_half_life_days": "1 to 28, or empty",
    "max_lift_day0_link_order": "1 or more, or empty",
    "max_lift_day1_link_order": "1 or more, or empty",
    "retrieved_at": "a time in UTC, YYYY-MM-DDTHH:MM:SSZ",
}
ALLOWED_BY_TABLE: dict[tuple[str, str], str] = {
    ("event_pages", "project"): "en.wikipedia",
    ("event_pages", "qid"): _QID_VALUES,
    ("views_api", "source"): "api",
    ("views_api", "country"): "empty",
    ("views_api", "noisy"): "0",
    ("views_dp", "source"): "dp",
    ("views_dp", "noisy"): "1",
    ("views_dp", "joined"): "0",
    ("views_dp", "qid"): "Q followed by digits",
    ("views_dp", "country"): "a two-letter code",
    ("country_status", "country"): "a two-letter code",
    ("country_status", "qid"): "Q followed by digits",
    ("attention", "source"): "api",
    ("attention", "country"): "empty",
    ("attention", "days_since_event"): "0 to 28",
}


class AccessError(RuntimeError):
    """The layer cannot be built from this pack."""


class TooLarge(Exception):
    """A CSV file passed its size limit while being written."""

    def __init__(self, rows: int, written: int, limit: int) -> None:
        super().__init__(f"passed {limit:,} bytes ({written:,} written) after {rows:,} rows")
        self.rows = rows
        self.written = written


def version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", version)[:3])


def has_layer(version: str) -> bool:
    """Whether a version carries the layer (from 0.2.0 on)."""
    return version_tuple(version) >= FIRST_VERSION


# --- cells and CSV files ------------------------------------------------------------------


def text_table(table: pa.Table) -> pa.Table:
    """The table with each column as the CSV writes it: yes and no as 1 and 0, times as ISO
    8601 in UTC, a list's items joined with "; " (an empty list as an empty cell)."""
    cols = []
    for f, col in zip(table.schema, table.columns, strict=True):
        t = f.type
        if pa.types.is_boolean(t):
            col = pc.cast(col, pa.int8())
        elif pa.types.is_timestamp(t):
            # Parquet hands back milliseconds; the times are whole seconds (a safe cast fails
            # loudly if one is not).
            seconds = pc.cast(col, pa.timestamp("s", tz=t.tz))
            col = pc.strftime(seconds, format="%Y-%m-%dT%H:%M:%SZ")
        elif pa.types.is_list(t):
            joined = pc.binary_join(pc.cast(col, pa.list_(pa.string())), LIST_JOIN)
            col = pc.if_else(pc.equal(joined, ""), pa.scalar(None, pa.string()), joined)
        cols.append(col)
    return pa.table(cols, names=table.column_names)


def text_schema(schema: pa.Schema) -> pa.Schema:
    return text_table(schema.empty_table()).schema


def table_batches(paths: Sequence[Path], table: str | None = None) -> Iterator[pa.Table]:
    """The rows of a table's Parquet files, file by file, batch by batch, as text columns;
    with ``table``, each file's rows in that table's order (:data:`SORT_KEYS`). Each monthly
    file holds one month of event dates, so sorting file by file sorts the whole."""
    keys = [(k, "ascending") for k in SORT_KEYS.get(table or "", ())]
    for path in paths:
        if not keys:
            for batch in pq.ParquetFile(path).iter_batches(batch_size=BATCH):
                yield text_table(pa.Table.from_batches([batch]))
            continue
        t = pq.read_table(path)
        t = t.take(pc.sort_indices(t, sort_keys=keys))
        for batch in t.to_batches(max_chunksize=BATCH):
            yield text_table(pa.Table.from_batches([batch], schema=t.schema))


def join_csv(pack: Path, sources: Sequence[str], sink: Any = None) -> dict[str, Any]:
    """The plain CSV of a table as one file: its gzipped files in order, the header once (the
    header has no line break in it). Written to ``sink`` when given; returns its bytes and
    SHA-256, and those of each source's plain content."""
    whole = _Count(sink)
    each: list[tuple[int, str]] = []
    header: bytes | None = None
    for rel in sources:
        one = _Count()
        with gzip.open(pack / rel, "rb") as fh:
            first = fh.readline()
            one.write(first)
            if header is None:
                header = first
                whole.write(first)
            elif first != header:
                raise AccessError(f"{rel}: its header differs from {sources[0]}'s.")
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                one.write(chunk)
                whole.write(chunk)
        each.append((one.n, one.h.hexdigest()))
    return {"csv_bytes": whole.n, "csv_sha256": whole.h.hexdigest(), "each": each}


class _Count(io.RawIOBase):
    """A sink that counts and hashes the bytes written through it and passes them on."""

    def __init__(self, sink: Any = None) -> None:
        self.sink, self.n, self.h = sink, 0, hashlib.sha256()

    def writable(self) -> bool:
        return True

    def write(self, b: Any) -> int:
        data = bytes(b)
        self.h.update(data)
        self.n += len(data)
        if self.sink is not None:
            self.sink.write(data)
        return len(data)

    def close(self) -> None:  # the writer closing its sink must not close the file below
        pass


def write_csv(
    target: Path, schema: pa.Schema, batches: Iterable[pa.Table], limit: int | None = None
) -> dict[str, Any]:
    """Write the rows as CSV, gzipped when ``target`` ends in ``.gz``. Returns the rows, the
    file's bytes and SHA-256, and the plain CSV's bytes and SHA-256. Raises :class:`TooLarge`
    (and leaves nothing behind) when the file passes ``limit`` bytes."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    rows = 0
    too_large: TooLarge | None = None
    with tmp.open("wb") as raw:
        disk = _Count(raw)
        gz = (
            gzip.GzipFile(filename="", mode="wb", fileobj=disk, compresslevel=GZIP_LEVEL, mtime=0)
            if target.name.endswith(".gz")
            else None
        )
        plain = _Count(gz if gz is not None else disk)
        writer = pacsv.CSVWriter(plain, schema, write_options=WRITE)
        for t in batches:
            writer.write_table(t.cast(schema))
            rows += t.num_rows
            if limit is not None and disk.n > limit:
                too_large = TooLarge(rows, disk.n, limit)
                break
        writer.close()
        if gz is not None:
            gz.close()
        if too_large is None and limit is not None and disk.n > limit:
            # gzip keeps its last bytes until it closes: the size is final only now.
            too_large = TooLarge(rows, disk.n, limit)
    if too_large is not None:
        tmp.unlink()
        raise too_large
    tmp.replace(target)
    return {
        "rows": rows,
        "bytes": disk.n,
        "sha256": disk.h.hexdigest(),
        "csv_bytes": plain.n,
        "csv_sha256": plain.h.hexdigest(),
    }


def csv_digest(schema: pa.Schema, batches: Iterable[pa.Table]) -> dict[str, Any]:
    """The plain CSV's rows, bytes and SHA-256, as :func:`write_csv` would write it."""
    sink = _Count()
    writer = pacsv.CSVWriter(sink, schema, write_options=WRITE)
    rows = 0
    for t in batches:
        writer.write_table(t.cast(schema))
        rows += t.num_rows
    writer.close()
    return {"rows": rows, "csv_bytes": sink.n, "csv_sha256": sink.h.hexdigest()}


def plain_digest(path: Path) -> tuple[int, str]:
    """The bytes and SHA-256 of a file's content, unzipped first when it ends in ``.gz``."""
    h, n = hashlib.sha256(), 0
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
            n += len(chunk)
    return n, h.hexdigest()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --- the start-here table -----------------------------------------------------------------


def _paths(pack: Path, files: Sequence[Mapping[str, Any]], table: str) -> list[Path]:
    return [pack / f["path"] for f in files if f["table"] == table]


def _read(pack: Path, files: Sequence[Mapping[str, Any]], table: str, columns=None) -> pa.Table:
    parts = [pq.read_table(p, columns=columns) for p in _paths(pack, files, table)]
    if not parts:
        raise AccessError(f"{pack}: no file of the table {table!r}")
    return pa.concat_tables(parts)


def _best(current: tuple | None, lift: float | None, order: int, rest: tuple) -> tuple | None:
    """The higher lift wins; on a tie, the lower link order."""
    if lift is None:
        return current
    if current is None or lift > current[0] or (lift == current[0] and order < current[1]):
        return (lift, order, *rest)
    return current


def start_here_table(pack: Path, files: Sequence[Mapping[str, Any]]) -> pa.Table:
    """One row per event: the ``events`` columns, then the revision's address and the
    per-event summaries (:data:`SUMMARY_FIELDS`)."""
    events = _read(pack, files, "events")
    ep = _read(pack, files, "event_pages", ["event_id", "qid", "page_id", "link_order"])
    su = _read(
        pack,
        files,
        "attention_summary",
        [
            "event_id",
            "qid",
            "page_id",
            "project",
            "lift_day0",
            "lift_day1",
            "peak_day",
            "half_life_days",
            "countries_day0",
            "languages_lift2",
        ],
    )
    su = su.filter(pc.equal(su["project"], EN))
    en: dict[tuple[str, tuple[str, Any]], tuple] = {}
    for row in zip(*(su[c].to_pylist() for c in su.column_names if c != "project"), strict=True):
        eid, qid, pid, *measures = row
        en[(eid, ("q", qid) if qid else ("p", pid))] = tuple(measures)
    links: dict[str, int] = {}
    items: dict[str, set[str]] = {}
    english: dict[str, int] = {}
    best0: dict[str, tuple | None] = {}
    best1: dict[str, tuple | None] = {}
    countries: dict[str, int | None] = {}
    languages: dict[str, int | None] = {}
    cols = [ep[c].to_pylist() for c in ("event_id", "qid", "page_id", "link_order")]
    for eid, qid, pid, order in zip(*cols, strict=True):
        links[eid] = links.get(eid, 0) + 1
        if qid:
            items.setdefault(eid, set()).add(qid)
        key = ("q", qid) if qid else (("p", pid) if pid is not None else None)
        m = en.get((eid, key)) if key is not None else None
        if m is None:
            continue
        lift0, lift1, peak, half, n_countries, n_languages = m
        english[eid] = english.get(eid, 0) + 1
        best0[eid] = _best(best0.get(eid), lift0, order, (peak, half))
        best1[eid] = _best(best1.get(eid), lift1, order, (peak, half))
        if n_countries is not None:
            countries[eid] = max(countries.get(eid) or 0, n_countries)
        if n_languages is not None:
            languages[eid] = max(languages.get(eid) or 0, n_languages)
    ids = events["event_id"].to_pylist()
    revisions = events["revision_id"].to_pylist()

    def pick(best: dict[str, tuple | None], k: int) -> list[Any]:
        return [None if best.get(e) is None else best[e][k] for e in ids]

    values: dict[str, list[Any]] = {
        "revision_url": [None if r is None else f"{REVISION_URL}{r}" for r in revisions],
        "links": [links.get(e, 0) for e in ids],
        "linked_items": [len(items.get(e, ())) for e in ids],
        "english_links": [english.get(e, 0) for e in ids],
    }
    for day, best in (("0", best0), ("1", best1)):
        values[f"max_lift_day{day}"] = pick(best, 0)
        values[f"max_lift_day{day}_link_order"] = pick(best, 1)
        values[f"max_lift_day{day}_peak_day"] = pick(best, 2)
        values[f"max_lift_day{day}_half_life_days"] = pick(best, 3)
    values["max_countries_day0"] = [countries.get(e) if e in english else None for e in ids]
    values["max_languages_lift2"] = [languages.get(e) if e in english else None for e in ids]
    out = events
    for name, typ in SUMMARY_FIELDS:
        out = out.append_column(pa.field(name, typ), pa.array(values[name], type=typ))
    return out


def longest_cell(table: pa.Table) -> int:
    """The most characters in one cell of the table's text form."""
    longest = 0
    t = text_table(table)
    for f, col in zip(t.schema, t.columns, strict=True):
        if pa.types.is_string(f.type) and len(col):
            longest = max(longest, pc.max(pc.utf8_length(col)).as_py() or 0)
    return longest


# --- the codebook ---------------------------------------------------------------------------


def type_words(t: pa.DataType) -> str:
    if pa.types.is_boolean(t):
        return "yes or no"
    if pa.types.is_integer(t):
        return "whole number"
    if pa.types.is_floating(t):
        return "number"
    if pa.types.is_date(t):
        return "date"
    if pa.types.is_timestamp(t):
        return "date and time (UTC)"
    if pa.types.is_list(t):
        inner = type_words(t.value_type)
        return f'list of {"dates" if inner == "date" else inner} (joined with "; " in CSV)'
    return "text"


def allowed(table: str, column: str, t: pa.DataType) -> str:
    if (table, column) in ALLOWED_BY_TABLE:
        return ALLOWED_BY_TABLE[(table, column)]
    if column in ALLOWED:
        return ALLOWED[column]
    if pa.types.is_boolean(t):
        return _BOOL
    if pa.types.is_date(t):
        return _DATE
    if pa.types.is_list(t) and pa.types.is_date(t.value_type):
        return "dates, YYYY-MM-DD"
    if pa.types.is_floating(t) or pa.types.is_integer(t):
        return "0 or more, or empty" if column != "excess_7" and column != "excess_28" else "any"
    return ""


def codebook_rows(tables: Sequence[tuple[str, pa.Schema, str]]) -> list[list[str]]:
    """Every column of every table (name, released schema, license), then of the start-here
    file, each with its type, meaning, allowed values and license."""
    rows: list[list[str]] = []
    for name, schema, lic in tables:
        for f in schema:
            meaning = MEANINGS.get(name, {}).get(f.name)
            if not meaning:
                raise AccessError(f"the codebook has no meaning for {name}.{f.name}")
            rows.append(
                [
                    name,
                    f.name,
                    type_words(f.type),
                    meaning,
                    allowed(name, f.name, f.type),
                    LICENSE_WORDS[lic],
                ]
            )
    events = next(s for n, s, _ in tables if n == "events")
    for f in events:
        rows.append(
            [
                START_HERE_TABLE,
                f.name,
                type_words(f.type),
                MEANINGS["events"][f.name],
                allowed("events", f.name, f.type),
                LICENSE_WORDS[CC_BY_SA],
            ]
        )
    for name, typ in SUMMARY_FIELDS:
        rows.append(
            [
                START_HERE_TABLE,
                name,
                type_words(typ),
                SUMMARY_MEANINGS[name],
                allowed(START_HERE_TABLE, name, typ),
                LICENSE_WORDS[CC_BY_SA],
            ]
        )
    return rows


def write_small_csv(path: Path, header: Sequence[str], rows: Iterable[Sequence[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def read_csv_rows(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.reader(fh))


# --- the workbook ---------------------------------------------------------------------------


def read_me_rows(version: str, rows: int) -> list[list[str]]:
    """The Read me sheet: what the data is, the license and credit, how to cite."""
    lines = [
        f"NewsAttention {version}: the events, with per-event summaries",
        "",
        "What this is. NewsAttention links each day's news events, as English Wikipedia's "
        "Current Events Portal lists them, to how many people read the Wikipedia articles each "
        "event links to, by language edition and by country. This workbook is a convenience "
        f"copy of the events table ({rows:,} events, one row per event) with per-event "
        "summaries of its links and of the attention its English articles got, taken from the "
        "tables event_pages and attention_summary. The full data are the Parquet tables of the "
        f"dataset, {citation.URL}.",
        "",
        "Sheets. Events: the rows. Fields: what each column holds (the same as codebook.csv).",
        "",
        "Cells. 1 is yes and 0 is no; an empty cell has no value; a list's items are joined "
        'with "; "; dates are YYYY-MM-DD and times are in UTC.',
        "",
        "License. This workbook holds the event text, so it is licensed as a whole under "
        "Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0, "
        "https://creativecommons.org/licenses/by-sa/4.0/). Event text from Wikipedia's Current "
        "Events Portal, by Wikipedia contributors; changed: wiki markup removed and the text "
        "split into one row per event. Each row names the portal page (portal_page) and the "
        "revision read (revision_id, and its address in revision_url), whose history lists the "
        "authors. The counts, links and measures of the other tables are CC0 1.0.",
        "",
        "How to cite. " + citation.apa(version, markdown=False),
        "",
        citation.WIKIPEDIA_CREDIT,
        "",
        "NewsAttention is not affiliated with, endorsed or sponsored by the Wikimedia "
        "Foundation. Wikipedia is a trademark of the Wikimedia Foundation.",
    ]
    return [[line] for line in lines]


def numeric_columns(schema: pa.Schema) -> frozenset[int]:
    return frozenset(
        i
        for i, f in enumerate(schema)
        if pa.types.is_integer(f.type)
        or pa.types.is_floating(f.type)
        or pa.types.is_boolean(f.type)
    )


def write_start_here_book(
    path: Path, version: str, start_here: Path, schema: pa.Schema, fields: Sequence[Sequence[str]]
) -> dict[str, int]:
    rows = read_csv_rows(start_here)
    return workbook.write_workbook(
        path,
        [
            workbook.Sheet(
                READ_ME_SHEET,
                read_me_rows(version, len(rows) - 1),
                header=False,
                widths=(120,),
                wrap=True,
            ),
            workbook.Sheet(EVENTS_SHEET, rows, numeric=numeric_columns(schema)),
            workbook.Sheet(
                FIELDS_SHEET,
                [list(CODEBOOK_HEADER[1:]), *(list(r[1:]) for r in fields)],
                widths=(30, 22, 80, 30, 14),
                wrap=True,
            ),
        ],
    )


# --- the build ------------------------------------------------------------------------------


def _entry(pack: Path, path: Path, kind: str, rows: int, lic: str, **more: Any) -> dict[str, Any]:
    return {
        "path": path.relative_to(pack).as_posix(),
        "kind": kind,
        "rows": rows,
        "bytes": path.stat().st_size,
        "sha256": sha256(path),
        "license": lic,
        **more,
    }


def csv_targets(
    files: Sequence[Mapping[str, Any]],
) -> list[tuple[str, str, int | None, list[str]]]:
    """Each table CSV file of a pack: (its path, its table, its year or None, the Parquet
    files it holds, in order). A yearly table's monthly files are named ``YYYY-MM.parquet``
    after the month of the event's date."""
    out: list[tuple[str, str, int | None, list[str]]] = []
    for name in dict.fromkeys(f["table"] for f in files):
        if name in PARQUET_ONLY:
            continue
        paths = [f["path"] for f in files if f["table"] == name]
        if name not in YEARLY:
            out.append((f"{CSV_DIR}/{name}.csv.gz", name, None, paths))
            continue
        for year in sorted({int(Path(p).stem[:4]) for p in paths}):
            part = [p for p in paths if Path(p).stem.startswith(f"{year}-")]
            out.append((f"{CSV_DIR}/{name}/{name}-{year}.csv.gz", name, year, part))
    return out


def _last_changed(entry: Mapping[str, Any], manifest: Mapping[str, Any]) -> str:
    """The version that last changed a file (a manifest before 0.2.1 does not say: its own)."""
    return str(entry.get("changed_in") or manifest.get("version", ""))


def build(
    pack: Path,
    version: str,
    files: Sequence[Mapping[str, Any]],
    tables: Sequence[tuple[str, pa.Schema, str]],
    say: Any = print,
    previous: Path | None = None,
    previous_manifest: Mapping[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Write the layer into the pack; return its manifest entries and facts.

    With ``previous`` (the previous version's pack, and its manifest), a file whose content is
    the same as the previous pack's file at the same path is carried over byte for byte (a
    gzipped CSV file by the SHA-256 of its plain content) and keeps the version that last
    changed it; every other file names ``version``.
    """
    prev_manifest = previous_manifest or {}
    prev_entries = {e["path"]: e for e in prev_manifest.get("access_files") or []}

    def last_changed(target: Path) -> str:
        """For a file whose bytes are its content: the previous pack's version for it when
        the previous pack's file has the same bytes."""
        rel = target.relative_to(pack).as_posix()
        old = prev_entries.get(rel)
        if previous is not None and old is not None and old.get("sha256") == sha256(target):
            return _last_changed(old, prev_manifest)
        return version

    entries: list[dict[str, Any]] = []
    table = start_here_table(pack, files)
    schema = text_schema(table.schema)
    longest = longest_cell(table)
    if table.num_rows + 1 > workbook.MAX_ROWS or longest > workbook.MAX_CELL:
        raise AccessError(
            f"the start-here file has {table.num_rows:,} rows and a cell of {longest:,} "
            f"characters; Excel takes {workbook.MAX_ROWS - 1:,} rows and {workbook.MAX_CELL:,}."
        )
    target = pack / START_HERE
    info = write_csv(target, schema, [text_table(table)])
    entries.append(
        _entry(pack, target, "start_here", info["rows"], CC_BY_SA, changed_in=last_changed(target))
    )
    rows = codebook_rows(tables)
    book = pack / START_HERE_XLSX
    fields = [r for r in rows if r[0] == START_HERE_TABLE]
    write_start_here_book(book, version, target, table.schema, fields)
    entries.append(
        _entry(
            pack, book, "start_here_xlsx", table.num_rows, CC_BY_SA, changed_in=last_changed(book)
        )
    )
    write_small_csv(pack / CODEBOOK, CODEBOOK_HEADER, rows)
    entries.append(
        _entry(
            pack, pack / CODEBOOK, "codebook", len(rows), CC0,
            changed_in=last_changed(pack / CODEBOOK),
        )
    )  # fmt: skip
    say(f"layer: {START_HERE} {table.num_rows:,} rows; {START_HERE_XLSX}; {CODEBOOK} {len(rows)}")
    specs = {name: (release_schema, lic) for name, release_schema, lic in tables}
    carried = 0
    for rel, name, year, parts in csv_targets(files):
        release_schema, lic = specs[name]
        text = text_schema(release_schema)
        paths = [pack / p for p in parts]
        target = pack / rel
        old = prev_entries.get(rel)
        same = None
        if previous is not None and old is not None and (previous / rel).exists():
            digest = csv_digest(text, table_batches(paths, name))
            if digest["csv_sha256"] == old.get("csv_sha256"):
                same = digest
        if same is not None and previous is not None and old is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(previous / rel, target)
            info, last = same, _last_changed(old, prev_manifest)
            carried += 1
        else:
            try:
                info = write_csv(target, text, table_batches(paths, name), CSV_MAX_BYTES)
            except TooLarge as exc:
                raise AccessError(
                    f"{rel}: passed {CSV_MAX_BYTES:,} bytes gzipped after {exc.rows:,} rows; "
                    "a CSV file of the layer must stay under it (split the table finer, or "
                    "list it in PARQUET_ONLY)."
                ) from None
            last = version
        more: dict[str, Any] = {"table": name}
        if year is not None:
            more["year"] = year
        more |= {"csv_bytes": info["csv_bytes"], "csv_sha256": info["csv_sha256"]}
        entries.append(
            _entry(pack, target, "table_csv", info["rows"], lic, **more, changed_in=last)
        )
    csv_entries = [e for e in entries if e["kind"] == "table_csv"]
    say(
        f"layer: {len(csv_entries)} table CSV files, {carried} carried over from "
        f"{prev_manifest.get('version') or 'no previous pack'}"
    )
    csv_tables: dict[str, dict[str, Any]] = {}
    for name in dict.fromkeys(e["table"] for e in csv_entries):
        mine = [e for e in csv_entries if e["table"] == name]
        joined = join_csv(pack, [e["path"] for e in mine])
        csv_tables[name] = {
            "files": len(mine),
            "rows": sum(e["rows"] for e in mine),
            "bytes": sum(e["bytes"] for e in mine),
            "csv_bytes": joined["csv_bytes"],
            "csv_sha256": joined["csv_sha256"],
        }
        say(
            f"layer: {name}: {len(mine)} CSV file(s), {csv_tables[name]['bytes'] / 1e6:,.1f} MB "
            f"gzipped, {joined['csv_bytes'] / 1e6:,.1f} MB as one plain CSV"
        )
    facts = {
        "first_version": ".".join(map(str, FIRST_VERSION)),
        "start_here_rows": table.num_rows,
        "longest_cell": longest,
        "excel_max_rows": workbook.MAX_ROWS,
        "excel_max_cell": workbook.MAX_CELL,
        "csv_limit_bytes": CSV_MAX_BYTES,
        "csv_layout": CSV_LAYOUT,
        "csv_parquet_only": {
            t: why for t, why in PARQUET_ONLY.items() if any(f["table"] == t for f in files)
        },
        "csv_tables": csv_tables,
        "kaggle_csv": [t for t, c in csv_tables.items() if c["csv_bytes"] <= CSV_MAX_BYTES],
    }
    return entries, facts


def _as_read(text: str) -> str:
    """A cell's text as a workbook reads it back: no character XML cannot hold, and line
    breaks as XML normalizes them."""
    return workbook.clean(text).replace("\r\n", "\n").replace("\r", "\n")


def yearly(manifest: Mapping[str, Any]) -> bool:
    """Whether the pack's table CSV files are one per year (from 0.2.1) or one per table."""
    return (manifest.get("access") or {}).get("csv_layout") == CSV_LAYOUT


def _table_targets(manifest: Mapping[str, Any]) -> list[tuple[str, str, int | None, list[str]]]:
    files = manifest["files"]
    if yearly(manifest):
        return csv_targets(files)
    gone = set((manifest.get("access") or {}).get("csv_left_out") or {})
    return [
        (f"{CSV_DIR}/{t}.csv.gz", t, None, [f["path"] for f in files if f["table"] == t])
        for t in manifest["tables"]
        if t not in gone
    ]


def expected_paths(manifest: Mapping[str, Any]) -> list[str]:
    """The layer's files a pack of this version must hold."""
    return [START_HERE, START_HERE_XLSX, CODEBOOK, *(t[0] for t in _table_targets(manifest))]


def _year_problems(rel: str, name: str, year: int, paths: Sequence[Path]) -> list[str]:
    column = YEAR_OF[name]
    years: set[int] = set()
    for p in paths:
        col = pq.read_table(p, columns=[column])[column]
        if column == "event_id":
            years.update(int(v) for v in pc.unique(pc.utf8_slice_codeunits(col, 0, 4)).to_pylist())
        else:
            years.update(d.year for d in pc.unique(col).to_pylist() if d is not None)
    if years - {year}:
        return [f"{rel}: holds rows of the years {sorted(years - {year})}, not only {year}."]
    return []


def problems(
    pack: Path, manifest: Mapping[str, Any], tables: Sequence[tuple[str, pa.Schema, str]]
) -> list[str]:
    """Every problem of the layer: missing or unlisted files, and any file that does not say
    what the Parquet tables say (each CSV regenerated and compared by SHA-256)."""
    if not has_layer(manifest.get("version", "0")):
        return []
    out: list[str] = []
    listed = {e["path"]: e for e in manifest.get("access_files") or []}
    expected = expected_paths(manifest)
    for rel in expected:
        if rel not in listed:
            out.append(f"{rel}: a file of the easy-access layer is missing from the manifest.")
        elif not (pack / rel).exists():
            out.append(f"{rel}: a file of the easy-access layer is missing.")
    for rel in listed:
        if rel not in expected:
            out.append(f"{rel}: listed in the manifest, but no table or year of the pack has it.")
    facts = manifest.get("access") or {}
    if yearly(manifest):
        for name in facts.get("csv_parquet_only") or {}:
            if name not in PARQUET_ONLY:
                out.append(f"manifest.json: {name} is called Parquet only; its CSV files ship.")
    else:
        limit = facts.get("csv_limit_bytes", CSV_MAX_BYTES)
        for name, why in (facts.get("csv_left_out") or {}).items():
            if not why.get("bytes_written", 0) > limit:
                out.append(f"manifest.json: {name} is left out as CSV without passing the limit.")
    if out:
        return out
    files = manifest["files"]
    # The start-here file: regenerated from the Parquet tables, the same bytes.
    table = start_here_table(pack, files)
    want = csv_digest(text_schema(table.schema), [text_table(table)])
    if want["csv_sha256"] != sha256(pack / START_HERE):
        out.append(f"{START_HERE}: its rows differ from the events and measures it summarizes.")
    if table.num_rows + 1 > workbook.MAX_ROWS:
        out.append(f"{START_HERE}: more rows than Excel's {workbook.MAX_ROWS:,}.")
    if longest_cell(table) > workbook.MAX_CELL:
        out.append(f"{START_HERE}: a cell longer than Excel's {workbook.MAX_CELL:,} characters.")
    # The codebook: every column, as the code defines it.
    rows = codebook_rows(tables)
    if read_csv_rows(pack / CODEBOOK) != [list(CODEBOOK_HEADER), *rows]:
        out.append(f"{CODEBOOK}: not every column of every table, or not as defined.")
    # The workbook: its sheets, the same rows as the CSV, the fields.
    book = pack / START_HERE_XLSX
    names = workbook.sheet_names(book)
    if names != [READ_ME_SHEET, EVENTS_SHEET, FIELDS_SHEET]:
        out.append(f"{START_HERE_XLSX}: its sheets are {names}.")
    else:
        csv_rows = [[_as_read(c) for c in r] for r in read_csv_rows(pack / START_HERE)]
        got = workbook.read_sheet(book, EVENTS_SHEET)
        width = len(csv_rows[0])
        if [[_as_read(c) for c in r] + [""] * (width - len(r)) for r in got] != csv_rows:
            out.append(f"{START_HERE_XLSX}: the Events sheet differs from {START_HERE}.")
        fields = [list(CODEBOOK_HEADER[1:]), *(r[1:] for r in rows if r[0] == START_HERE_TABLE)]
        got_fields = workbook.read_sheet(book, FIELDS_SHEET)
        if [r + [""] * (5 - len(r)) for r in got_fields] != fields:
            out.append(f"{START_HERE_XLSX}: the Fields sheet differs from the codebook.")
        if not workbook.read_sheet(book, READ_ME_SHEET):
            out.append(f"{START_HERE_XLSX}: the Read me sheet is empty.")
    # Each table's CSV files: their content regenerated from the Parquet files, in order.
    specs = {name: (release_schema, lic) for name, release_schema, lic in tables}
    rows_of = {f["path"]: f["rows"] for f in files}
    by_table: dict[str, list[str]] = {}
    for rel, name, year, parts in _table_targets(manifest):
        e = listed[rel]
        release_schema, lic = specs[name]
        if e.get("license") != lic:
            out.append(f"{rel}: license {e.get('license')!r}; the table {name} is {lic}.")
        n, digest = plain_digest(pack / rel)
        if (n, digest) != (e["csv_bytes"], e["csv_sha256"]):
            out.append(f"{rel}: its content differs from the manifest.")
            continue
        paths = [pack / p for p in parts]
        regen = csv_digest(text_schema(release_schema), table_batches(paths, name))
        rows_want = sum(rows_of[p] for p in parts)
        if regen["csv_sha256"] != digest or regen["rows"] != rows_want:
            out.append(f"{rel}: its rows differ from the table's Parquet files.")
        elif e["rows"] != rows_want:
            out.append(f"{rel}: {e['rows']} rows in the manifest, {rows_want} in the table.")
        if year is not None:
            out += _year_problems(rel, name, year, paths)
        by_table.setdefault(name, []).append(rel)
    if yearly(manifest):
        whole = facts.get("csv_tables") or {}
        for name, rels in by_table.items():
            joined = join_csv(pack, rels)
            want_t = whole.get(name) or {}
            if (joined["csv_bytes"], joined["csv_sha256"]) != (
                want_t.get("csv_bytes"),
                want_t.get("csv_sha256"),
            ):
                out.append(f"manifest.json: the CSV of {name} as one file is not as listed.")
    return out


# --- the Kaggle mirror ----------------------------------------------------------------------


def kaggle_files(manifest: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """(name on Kaggle, what it is) of each layer file the mirror carries: the start-here files
    and the codebook as they are, and each table's CSV as one plain file (its gzipped files
    joined, the header once) when that file is at most :data:`CSV_MAX_BYTES`. Each item gives
    its kind, table, rows, license, its files in the pack, and the SHA-256 and bytes the
    Kaggle file must have."""
    out: list[tuple[str, dict[str, Any]]] = []
    layer = manifest.get("access_files") or []
    for e in layer:
        if e["kind"] != "table_csv":
            out.append(
                (
                    Path(e["path"]).name,
                    {
                        "kind": e["kind"], "table": e.get("table"), "rows": e["rows"],
                        "license": e["license"], "sources": [e["path"]],
                        "sha256": e["sha256"], "bytes": e["bytes"],
                    },
                )
            )  # fmt: skip
    whole = (manifest.get("access") or {}).get("csv_tables")
    if whole is None:  # 0.2.0: one gzipped file per table
        whole = {
            e["table"]: {
                "rows": e["rows"],
                "csv_bytes": e["csv_bytes"],
                "csv_sha256": e["csv_sha256"],
            }
            for e in layer
            if e["kind"] == "table_csv"
        }
    for name, w in whole.items():
        if w["csv_bytes"] > CSV_MAX_BYTES:
            continue
        mine = [e for e in layer if e["kind"] == "table_csv" and e["table"] == name]
        out.append(
            (
                f"{name}.csv",
                {
                    "kind": "table_csv", "table": name, "rows": w["rows"],
                    "license": mine[0]["license"], "sources": [e["path"] for e in mine],
                    "sha256": w["csv_sha256"], "bytes": w["csv_bytes"],
                },
            )
        )  # fmt: skip
    return out


def build_kaggle(pack: Path, out: Path, manifest: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Copy the layer into the Kaggle folder: the start-here files and the codebook as they
    are, each table's CSV files joined into one plain file. Returns the Kaggle manifest's
    entries."""
    entries = []
    for name, f in kaggle_files(manifest):
        target = out / name
        if f["kind"] == "table_csv":
            with target.open("wb") as dst:
                join_csv(pack, f["sources"], dst)
        else:
            target.write_bytes((pack / f["sources"][0]).read_bytes())
        entries.append(
            {
                "path": name,
                "kind": f["kind"],
                "table": f["table"],
                "rows": f["rows"],
                "bytes": target.stat().st_size,
                "sha256": sha256(target),
                "license": f["license"],
                "from": f["sources"],
            }
        )
    return entries


def kaggle_problems(
    out: Path, kaggle_manifest: Mapping[str, Any], pack_manifest: Mapping[str, Any]
) -> list[str]:
    """The Kaggle folder's layer files against the pack's."""
    if not has_layer(pack_manifest.get("version", "0")):
        return []
    problems_: list[str] = []
    have = {e["path"]: e for e in kaggle_manifest.get("access_files") or []}
    for name, f in kaggle_files(pack_manifest):
        k = have.get(name)
        path = out / name
        if k is None or not path.exists():
            problems_.append(f"Kaggle folder: {name} of the easy-access layer is missing.")
            continue
        if sha256(path) != f["sha256"] or k["sha256"] != f["sha256"]:
            what = f"CSV files of {f['table']}" if f["kind"] == "table_csv" else f["sources"][0]
            problems_.append(f"Kaggle folder: {name} differs from the pack's {what}.")
    for p in out.iterdir():
        if p.name.lower().startswith("readme"):
            problems_.append("Kaggle folder: a README file (the description is the page).")
        if p.name.endswith(".gz"):
            problems_.append(f"Kaggle folder: {p.name} is gzipped; Kaggle unpacks it on upload.")
    return problems_


# --- the card's and the Kaggle description's "Start here" ---------------------------------


def r_lines(kaggle: bool = False) -> str:
    """Base R that joins the events with their measures, from the CSV files (on Hugging Face,
    every year's file, found by a wildcard)."""
    if kaggle:
        at = f"{KAGGLE_INPUT}/%s.csv"
        return "\n".join(
            [
                f'events <- read.csv("{at % "events"}", encoding = "UTF-8")',
                f'measures <- read.csv("{at % "attention_summary"}", encoding = "UTF-8")',
                'x <- merge(events, measures, by = "event_id")',
            ]
        )
    return "\n".join(
        [
            "read_years <- function(t) {",
            f'  files <- Sys.glob(sprintf("{CSV_DIR}/%s/%s-*.csv.gz", t, t))',
            '  do.call(rbind, lapply(files, read.csv, encoding = "UTF-8"))',
            "}",
            'events <- read_years("events")',
            'measures <- read_years("attention_summary")',
            'x <- merge(events, measures, by = "event_id")',
        ]
    )


def python_lines(kaggle: bool = False) -> str:
    """Python (pandas) that does the same join: on Hugging Face from every year's CSV file,
    found by a wildcard; on Kaggle from the Parquet files."""
    if kaggle:
        at = f"{KAGGLE_INPUT}/%s.parquet"
        return "\n".join(
            [
                "import pandas as pd",
                f'events = pd.read_parquet("{at % "events"}")',
                f'x = events.merge(pd.read_parquet("{at % "attention_summary"}"), on="event_id")',
            ]
        )
    return "\n".join(
        [
            "import glob",
            "import pandas as pd",
            "def read_years(t):",
            f'    files = sorted(glob.glob(f"{CSV_DIR}/{{t}}/{{t}}-*.csv.gz"))',
            "    return pd.concat(pd.read_csv(f) for f in files)",
            'events = read_years("events")',
            'x = events.merge(read_years("attention_summary"), on="event_id")',
        ]
    )


def _mb(n: int) -> str:
    return f"{n / 1e6:,.1f} MB"


WHAT = {
    "start_here": "every event, one row each, with per-event summaries",
    "start_here_xlsx": "the same rows in Excel, with a Read me and a Fields sheet",
    "codebook": "every column of every table: type, meaning, allowed values, license",
    "table_csv": "the table `{}` as CSV",
}


def access_table(manifest: Mapping[str, Any], kaggle: bool = False) -> str:
    """The table of the layer's files (file, what it is, rows, size, license); on Hugging Face
    a table's yearly files share one row, their folder."""
    rows = ["| File | What it is | Rows | Size | License |", "|---|---|---:|---:|---|"]

    def row(name: str, what: str, n: int, size: int, lic: str) -> None:
        rows.append(f"| `{name}` | {what} | {n:,} | {_mb(size)} | {LICENSE_WORDS[lic]} |")

    if kaggle:
        for name, f in kaggle_files(manifest):
            row(name, WHAT[f["kind"]].format(f["table"]), f["rows"], f["bytes"], f["license"])
        return "\n".join(rows)
    layer = manifest.get("access_files") or []
    for e in layer:
        if e["kind"] != "table_csv":
            row(e["path"], WHAT[e["kind"]], e["rows"], e["bytes"], e["license"])
    tables_ = [e for e in layer if e["kind"] == "table_csv"]
    for name in dict.fromkeys(e["table"] for e in tables_):
        mine = [e for e in tables_ if e["table"] == name]
        n, size, lic = (
            sum(e["rows"] for e in mine),
            sum(e["bytes"] for e in mine),
            mine[0]["license"],
        )
        years = [e["year"] for e in mine if "year" in e]
        if years:
            what = (
                WHAT["table_csv"].format(name)
                + f", one file per year of the event's date ({min(years)} to {max(years)}; "
                + f"{len(mine)} file{'s' if len(mine) > 1 else ''})"
            )
            row(f"{CSV_DIR}/{name}/", what, n, size, lic)
        else:
            row(mine[0]["path"], WHAT["table_csv"].format(name), n, size, lic)
    return "\n".join(rows)


def _parquet_only(manifest: Mapping[str, Any]) -> list[str]:
    facts = manifest.get("access") or {}
    if yearly(manifest):
        return list(facts.get("csv_parquet_only") or {})
    return list(facts.get("csv_left_out") or {})


def _one_year(manifest: Mapping[str, Any]) -> str:
    """The path of the latest yearly CSV file of events (for the card's examples)."""
    years = [
        e["year"]
        for e in manifest.get("access_files") or []
        if e["kind"] == "table_csv" and e.get("table") == "events" and "year" in e
    ]
    return f"{CSV_DIR}/events/events-{max(years)}.csv.gz" if years else f"{CSV_DIR}/events.csv.gz"


def start_here_section(manifest: Mapping[str, Any], kaggle: bool = False) -> str:
    """The "Start here" section (Markdown, its heading included), for the card or, with
    ``kaggle``, for the Kaggle description (flat file names); empty before 0.2.0."""
    if not has_layer(manifest.get("version", "0")) or not manifest.get("access_files"):
        return ""
    facts = manifest.get("access") or {}
    n = facts.get("start_here_rows", 0)
    gone = _parquet_only(manifest)
    k_have = {f["table"] for name, f in kaggle_files(manifest) if f["kind"] == "table_csv"}
    k_gone = [t for t in manifest["tables"] if t not in k_have]
    parquet_of = (lambda t: f"`{t}.parquet`") if kaggle else (lambda t: f"`{t}/`")
    one = _one_year(manifest)
    if kaggle:
        csv_sentence = "The tables also come as CSV files (`events.csv` and the rest)."
    elif yearly(manifest):
        csv_sentence = (
            "The tables also come as gzipped CSV files in `csv/`: one file per year of the "
            f"event's date for the tables of events (`{one}` and the rest), and one file each "
            "for `pages` and `series`."
        )
    else:
        csv_sentence = (
            "Every table also comes as one gzipped CSV file in `csv/` (`csv/events.csv.gz` and "
            "the rest)."
        )
    lines = [
        "## Start here",
        "",
        "**Which file to download.**",
        f"- **To look at the events in a spreadsheet:** `{START_HERE}`, every event ({n:,} rows, "
        "one row per event): its date, category and text, the portal page and revision it was "
        "read from, and a summary of its links and of the attention they got (how many links, "
        "Wikidata items and English articles it links; the highest day-0 and day-1 lift over "
        "its English articles, with that article's peak day and half-life; the most countries "
        f"and languages any of them reached). The same rows in Excel: `{START_HERE_XLSX}`, with "
        "a Read me sheet and a Fields sheet. Both hold the event text, so both are CC BY-SA 4.0.",
        f"- **To know what a column means:** `{CODEBOOK}`: every column of every table and of "
        "the start-here file, with its type, meaning, allowed values and license.",
        "- **For analysis:** the Parquet files, "
        + ("one file per table" if kaggle else "one folder per table (the configurations)")
        + ", are the full release. Parquet is a compressed file format for tables that keeps "
        "each column's type; R, Python and DuckDB read it directly. " + csv_sentence,
        "",
    ]
    out_as_csv = k_gone if kaggle else gone
    if out_as_csv:
        if kaggle:
            size = "over 500 MB as a CSV file"
        elif yearly(manifest):
            size = "keyed by the day of the views, and over 500 MB as one gzipped CSV file"
        else:
            size = "over 500 MB as a gzipped CSV file"
        lines.append(
            f"Parquet only ({size}): "
            + ", ".join(f"`{t}` ({parquet_of(t)})" for t in out_as_csv)
            + "."
        )
        on_hub = [t for t in out_as_csv if t not in gone]
        if kaggle and on_hub:
            lines.append(
                "Their gzipped CSV files are on Hugging Face, in `csv/`: "
                + ", ".join(f"`{t}`" for t in on_hub)
                + f" ({citation.URL})."
            )
        views = [t for t in gone if t in ("views_api", "views_dp")]
        if views:
            lines.append(
                "The views around each event come as CSV all the same: `attention` holds each "
                "event's language views on days 0 to 28 with the baseline and the lift, and "
                "`country_status` its country counts on days 0 and 1 against the 28 days before"
                + (
                    " (on Kaggle as far as their CSV files are here; on Hugging Face in `csv/`)."
                    if kaggle
                    else "."
                )
            )
        lines.append("")
    lines += [
        access_table(manifest, kaggle),
        "",
        "**Opening the files.**",
        f"- **Excel:** open `{START_HERE_XLSX}`. For a CSV file, use Data > From Text/CSV and "
        "choose UTF-8 (a double-click can garble accented letters)"
        + ("." if kaggle else "; unzip a `.csv.gz` file first."),
        "- **SPSS:** File > Import Data > CSV Data, on a CSV file"
        + ("." if kaggle else " (unzip a `.csv.gz` file first)."),
        '- **Stata:** `import delimited using "events.csv", varnames(1) encoding(utf-8) '
        "bindquote(strict)`" + ("." if kaggle else ", on an unzipped CSV file."),
        "- **R:** `read.csv("
        + (f'"{KAGGLE_INPUT}/events.csv"' if kaggle else f'"{one}"')
        + ")` reads a "
        + ("CSV file" if kaggle else "gzipped CSV file as it is")
        + "; `arrow::read_parquet("
        + (f'"{KAGGLE_INPUT}/events.parquet"' if kaggle else '"events/2026-11.parquet"')
        + ")` reads a Parquet file"
        + ("." if kaggle else ', and `arrow::open_dataset("events")` a whole table.'),
        "- **Python:** `pandas.read_parquet("
        + (f'"{KAGGLE_INPUT}/events.parquet"' if kaggle else '"events"')
        + ")` reads "
        + ("a table" if kaggle else "a table's folder")
        + ", and `pandas.read_csv("
        + (f'"{KAGGLE_INPUT}/events.csv"' if kaggle else f'"{one}"')
        + ")` "
        + ("its CSV." if kaggle else "one year's CSV file."),
        "",
        "In the CSV files and the workbook, 1 is yes and 0 is no, an empty cell has no value, a "
        'list\'s items are joined with "; ", dates are YYYY-MM-DD and times are in UTC.',
        "",
        "**Joining the events with their measures** (one row per event, linked item and language "
        "edition). In R, from the CSV files"
        + ("" if kaggle else " (every year's file, found by a wildcard)")
        + ":",
        "",
        "```r",
        r_lines(kaggle),
        "```",
        "",
        "In Python, from the Parquet files:" if kaggle else "In Python (pandas), the same:",
        "",
        "```python",
        python_lines(kaggle),
        "```",
        "",
        (
            f"On Kaggle the files are in `{KAGGLE_INPUT}/` in a notebook, or use the Download "
            "button."
            if kaggle
            else "Every file is on the Files and versions tab; to download them all: "
            f"`hf download {citation.URL.split('datasets/')[1]} --repo-type dataset --local-dir "
            "newsattention`, then run the lines above in that folder."
        ),
    ]
    return "\n".join(lines) + "\n"


def licenses_section(manifest: Mapping[str, Any]) -> str:
    """LICENSES.md's paragraph on the layer's files; empty before 0.2.0."""
    if not manifest.get("access_files"):
        return ""
    return (
        "## The easy-access files\n\n"
        f"- `{START_HERE}` and `{START_HERE_XLSX}` hold the event text with per-event summaries "
        "of the CC0 tables, so each is licensed as a whole under CC BY-SA 4.0, with the credit "
        "above.\n"
        f"- `{CODEBOOK}` is under CC0 1.0.\n"
        f"- Each CSV file of a table (`{CSV_DIR}/` on Hugging Face) carries its table's license: "
        "`events` CC BY-SA 4.0, every other table CC0 1.0.\n"
    )
