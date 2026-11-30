"""The easy-access layer on invented tables: the start-here file and workbook, the codebook, a
CSV of each table, the Kaggle copies, and the release check that holds them to the Parquet files.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from newsattention import access, cli, release, tables, workbook
from tests.test_release import E1, E2, OCT1, OCT2, make_store, make_tables, write

BUILT = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def richer_summary(t: Path) -> None:
    """Measures with a tie on day 0, a page with no item, and a French row that must not count."""
    rows = {name: [] for name in tables.SUMMARY_SCHEMA.names}

    def add(eid, day, qid, pid, project, l0, l1, peak, half, countries, langs):
        values = dict.fromkeys(tables.SUMMARY_SCHEMA.names)
        values.update(
            event_id=eid, event_date=day, qid=qid, page_id=pid, project=project, baseline=50.0,
            views_day0=100, lift_day0=l0, lift_day1=l1, peak_day=peak, peak_views=100,
            half_life_days=half, half_life_censored=half is None, observed_days=3,
            joined=False, countries_day0=countries, languages_lift2=langs,
        )  # fmt: skip
        for k, v in values.items():
            rows[k].append(v)

    add(E1, OCT1, "Q1", None, "en.wikipedia", 3.0, 2.0, 0, 2, 5, 2)
    add(E1, OCT1, None, 99, "en.wikipedia", 3.0, 4.0, 1, None, 1, 0)
    add(E1, OCT1, "Q1", None, "fr.wikipedia", 9.0, 9.0, 0, 1, 5, 2)
    add(E2, OCT2, "Q2", None, "en.wikipedia", None, None, 0, 1, 0, 0)
    write(t / "attention_summary" / "2026-10.parquet", rows, tables.SUMMARY_SCHEMA)


E0, DEC31 = "2025-12-31-00aa11bb", date(2025, 12, 31)


def add_older_year(t: Path) -> None:
    """One invented event on 2025-12-31, in every table keyed by an event's date."""
    when = datetime(2026, 1, 2, tzinfo=timezone.utc)
    write(
        t / "events" / "2025-12.parquet",
        {
            "event_id": [E0], "date": [DEC31], "category": ["Arts and culture"],
            "text": ["An invented choir of Fakeland sings a new year song for the whole coast."],
            "portal_page": ["Portal:Current events/2025 December 31"], "revision_id": [100],
            "source_domains": [["example.net"]], "story_titles": [[]], "depth": [0],
            "retrieved_at": [when],
        },
        tables.EVENTS_SCHEMA,
    )  # fmt: skip
    write(
        t / "event_pages" / "2025-12.parquet",
        {
            "event_id": [E0], "qid": ["Q1"], "project": ["en.wikipedia"], "page_id": [11],
            "page_title": ["Fakeland"], "link_order": [1], "in_text": [True],
            "story_level": [None], "role": ["context"], "role_confidence": ["low"],
        },
        tables.EVENT_PAGES_SCHEMA,
    )  # fmt: skip
    write(
        t / "attention" / "2025-12.parquet",
        {
            "event_id": [E0], "event_date": [DEC31], "qid": ["Q1"], "page_id": [None],
            "project": ["en.wikipedia"], "country": [""], "date": [DEC31],
            "days_since_event": [0], "views": [80], "baseline": [40.0], "lift": [2.0],
            "source": ["api"],
        },
        tables.ATTENTION_SCHEMA,
    )  # fmt: skip
    summary = dict.fromkeys(tables.SUMMARY_SCHEMA.names)
    summary.update(
        event_id=E0, event_date=DEC31, qid="Q1", project="en.wikipedia", baseline=40.0,
        views_day0=80, lift_day0=2.0, peak_day=0, peak_views=80, half_life_censored=False,
        observed_days=1, joined=False, countries_day0=0, languages_lift2=0,
    )  # fmt: skip
    write(
        t / "attention_summary" / "2025-12.parquet",
        {k: [v] for k, v in summary.items()},
        tables.SUMMARY_SCHEMA,
    )
    write(
        t / "country_status" / "2025-12.parquet",
        {
            "event_id": [E0], "event_date": [DEC31], "qid": ["Q1"], "project": ["en.wikipedia"],
            "country": ["FR"], "country_status": ["not_published"],
            "baseline_published_days": [0], "baseline_file_days": [28],
            "baseline_median": [None], "views_day0": [None], "views_day1": [None],
            "lift_day0": [None], "older_method_days": [0],
        },
        tables.COUNTRY_SCHEMA,
    )  # fmt: skip


def build(tmp_path: Path, version: str = "0.2.0", name: str = "pack") -> Path:
    t = make_tables(tmp_path) if not (tmp_path / "tables").exists() else tmp_path / "tables"
    richer_summary(t)
    store = tmp_path / "store"
    log = tmp_path / "usage.csv"
    if not store.exists():
        store, log = make_store(tmp_path)
    out = tmp_path / name
    release.build_pack(t, out, version, store_root=store, logs=[log], built_at=BUILT)
    return out


@pytest.fixture
def pack(tmp_path: Path) -> Path:
    return build(tmp_path)


def manifest_of(pack: Path) -> dict:
    return json.loads((pack / "manifest.json").read_text())


def rows_of(path: Path) -> list[dict[str, str]]:
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_the_layer_is_built_listed_and_passes_the_check(pack: Path):
    m = manifest_of(pack)
    assert release.check_pack(pack) == []
    paths = [e["path"] for e in m["access_files"]]
    assert paths[:3] == [access.START_HERE, access.START_HERE_XLSX, access.CODEBOOK]
    yearly = [f"csv/{t}/{t}-2026.csv.gz" for t in access.YEARLY]
    assert sorted(paths[3:]) == sorted([*yearly, "csv/pages.csv.gz", "csv/series.csv.gz"])
    lic = {e["path"]: e["license"] for e in m["access_files"]}
    assert lic[access.START_HERE] == lic[access.START_HERE_XLSX] == release.CC_BY_SA
    assert lic["csv/events/events-2026.csv.gz"] == release.CC_BY_SA
    assert lic["csv/series.csv.gz"] == release.CC0
    assert lic[access.CODEBOOK] == release.CC0
    facts = m["access"]
    assert facts["start_here_rows"] == 2 and facts["csv_layout"] == "yearly"
    assert set(facts["csv_parquet_only"]) == {"views_api", "views_dp"}
    assert set(facts["csv_tables"]) == set(release.SPECS) - {"views_api", "views_dp"}
    assert all(e["changed_in"] == "0.2.0" for e in m["access_files"])
    # The Parquet files and their totals are those of a pack without the layer.
    assert all(f["path"].endswith(".parquet") for f in m["files"])
    assert m["rows"] == sum(f["rows"] for f in m["files"])


def test_the_start_here_file_summarizes_each_event_from_existing_measures(pack: Path):
    rows = {r["event_id"]: r for r in rows_of(pack / access.START_HERE)}
    one, two = rows[E1], rows[E2]
    assert one["revision_url"] == "https://en.wikipedia.org/w/index.php?oldid=101"
    assert (one["links"], one["linked_items"], one["english_links"]) == ("2", "1", "2")
    # A tie on day 0 goes to the lower link order; the French row does not count.
    assert (one["max_lift_day0"], one["max_lift_day0_link_order"]) == ("3", "1")
    assert (one["max_lift_day0_peak_day"], one["max_lift_day0_half_life_days"]) == ("0", "2")
    assert (one["max_lift_day1"], one["max_lift_day1_link_order"]) == ("4", "2")
    assert one["max_lift_day1_half_life_days"] == ""  # censored
    assert (one["max_countries_day0"], one["max_languages_lift2"]) == ("5", "2")
    assert two["max_lift_day0"] == "" and two["max_lift_day0_link_order"] == ""
    assert (two["english_links"], two["max_countries_day0"]) == ("1", "0")
    # The events' own columns, as the CSV writes them.
    assert one["text"].startswith("An invented storm") and one["story_titles"] != ""
    assert two["story_titles"] == ""  # an empty list is an empty cell
    assert one["retrieved_at"] == "2026-10-03T00:00:00Z"
    assert list(rows_of(pack / access.START_HERE)[0])[: len(tables.EVENTS_SCHEMA)] == (
        tables.EVENTS_SCHEMA.names
    )


def test_the_workbook_holds_the_same_rows_a_read_me_and_the_fields(pack: Path):
    book = pack / access.START_HERE_XLSX
    assert workbook.sheet_names(book) == ["Read me", "Events", "Fields"]
    read_me = " ".join(r[0] for r in workbook.read_sheet(book, "Read me") if r)
    assert "convenience copy of the events table" in read_me
    assert "CC BY-SA 4.0" in read_me and "Wikipedia contributors" in read_me
    assert "Kraishan, O. (2026). NewsAttention" in read_me and "(Version 0.2.0)" in read_me
    events = workbook.read_sheet(book, "Events")
    with (pack / access.START_HERE).open(encoding="utf-8", newline="") as fh:
        want = list(csv.reader(fh))
    assert [r + [""] * (len(want[0]) - len(r)) for r in events] == want
    fields = workbook.read_sheet(book, "Fields")
    assert fields[0] == ["column", "type", "meaning", "allowed_values", "license"]
    assert [r[0] for r in fields[1:]] == want[0]
    # numbers are numbers, text is text
    with zipfile.ZipFile(book) as zf:
        xml = zf.read("xl/worksheets/sheet2.xml").decode()
    assert '<c r="F2"><v>101</v></c>' in xml  # revision_id
    assert '<c r="A2" t="inlineStr">' in xml  # event_id


def test_the_codebook_holds_every_column_of_every_table_and_of_the_start_here_file(pack: Path):
    rows = rows_of(pack / access.CODEBOOK)
    have = {(r["table"], r["column"]) for r in rows}
    for spec in release.TABLES:
        for name in release.release_schema(spec).names:
            assert (spec.name, name) in have
    assert ("event_pages", "role") not in have
    start = [r["column"] for r in rows if r["table"] == access.START_HERE_TABLE]
    assert start == [*tables.EVENTS_SCHEMA.names, *(n for n, _ in access.SUMMARY_FIELDS)]
    assert all(r["meaning"] and r["type"] and r["license"] for r in rows)
    by = {(r["table"], r["column"]): r for r in rows}
    assert by[("country_status", "country_status")]["allowed_values"].startswith("tracked, ")
    assert by[("events", "text")]["license"] == "CC BY-SA 4.0"
    assert by[(access.START_HERE_TABLE, "links")]["license"] == "CC BY-SA 4.0"
    assert by[("views_dp", "views")]["license"] == "CC0 1.0"
    assert by[("event_pages", "in_text")]["allowed_values"].startswith("1 (yes) or 0 (no)")


def test_each_table_csv_says_what_its_parquet_files_say(pack: Path):
    m = manifest_of(pack)
    for e in m["access_files"]:
        if e["kind"] != "table_csv":
            continue
        rows = rows_of(pack / e["path"])
        assert len(rows) == m["tables"][e["table"]]["rows"] == e["rows"]
        assert list(rows[0]) == m["tables"][e["table"]]["columns"]
    series = rows_of(pack / "csv/series.csv.gz")
    assert series[0]["joined"] == "1" and series[1]["joined"] == "0"
    pages = rows_of(pack / "csv/pages.csv.gz")
    assert pages[0]["old_titles"] == "Fake Land" and pages[0]["move_dates"] == "2025-01-01"
    assert not (pack / "csv" / "views_api.csv.gz").exists()
    # the same rows give the same bytes: no time in the gzip header
    raw = (pack / "csv/events/events-2026.csv.gz").read_bytes()
    assert raw[4:8] == b"\0\0\0\0"


def test_the_check_fails_when_a_layer_file_is_missing_or_says_something_else(
    pack: Path, tmp_path: Path
):
    m = manifest_of(pack)
    # a start-here row changed, its manifest entry updated: still caught against the tables
    text = (pack / access.START_HERE).read_text().replace(",2,1,2,3,", ",2,1,2,30,")
    (pack / access.START_HERE).write_text(text)
    for e in m["access_files"]:
        if e["path"] == access.START_HERE:
            e["bytes"] = (pack / access.START_HERE).stat().st_size
            e["sha256"] = access.sha256(pack / access.START_HERE)
    (pack / "manifest.json").write_text(json.dumps(m))
    problems = release.check_pack(pack)
    assert any("differ from the events and measures" in p for p in problems)
    assert any("Events sheet differs" in p for p in problems)
    # a missing layer file
    other = build(tmp_path, name="pack2")
    (other / access.CODEBOOK).unlink()
    problems = release.check_pack(other)
    assert any("codebook.csv: listed in the manifest but missing" in p for p in problems)
    # a missing manifest entry
    m2 = manifest_of(other)
    m2["access_files"] = [e for e in m2["access_files"] if e["path"] != "csv/series.csv.gz"]
    (other / "manifest.json").write_text(json.dumps(m2))
    problems = release.check_pack(other)
    assert any(
        "csv/series.csv.gz: a file of the easy-access layer is missing" in p for p in problems
    )
    # a listed file no table or year has
    m3 = manifest_of(pack)
    extra = dict(m3["access_files"][-1], path="csv/events/events-1999.csv.gz")
    m3["access_files"].append(extra)
    (pack / "manifest.json").write_text(json.dumps(m3))
    assert any("no table or year of the pack has it" in p for p in release.check_pack(pack))


def test_the_views_are_parquet_only_and_the_card_says_so(pack: Path):
    card = (pack / "README.md").read_text()
    assert (
        "Parquet only (keyed by the day of the views, and over 500 MB as one gzipped CSV file): "
        "`views_api` (`views_api/`), `views_dp` (`views_dp/`)."
    ) in card
    assert "`attention` holds each event's language views on days 0 to 28" in card
    assert "one file per year of the event's date (2026 to 2026; 1 file)" in card
    # a table called Parquet only that is not is refused
    m = manifest_of(pack)
    m["access"]["csv_parquet_only"]["series"] = "made up"
    (pack / "manifest.json").write_text(json.dumps(m))
    assert any("series is called Parquet only" in p for p in release.check_pack(pack))


def test_a_csv_file_over_the_limit_stops_the_build(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(access, "CSV_MAX_BYTES", 10)
    with pytest.raises(access.AccessError, match="must stay under it"):
        build(tmp_path)


def test_write_csv_stops_at_its_limit_and_leaves_nothing(tmp_path: Path):
    t = access.text_table(pa.table({"a": list(range(5000))}))
    target = tmp_path / "x.csv.gz"
    with pytest.raises(access.TooLarge) as exc:
        access.write_csv(target, t.schema, [t.slice(0, 2500), t.slice(2500)], limit=5)
    assert exc.value.rows == 2500 and exc.value.written > 5
    assert not target.exists() and not (tmp_path / "x.csv.gz.part").exists()
    info = access.write_csv(tmp_path / "y.csv", t.schema, [t])
    assert info["rows"] == 5000 and info["bytes"] == info["csv_bytes"]


def test_the_card_starts_here_and_its_configs_read_parquet_only(pack: Path):
    card = (pack / "README.md").read_text()
    front, body = card.split("\n---\n", 1)
    assert "csv" not in front and "xlsx" not in front
    first_heading = next(line for line in body.splitlines() if line.startswith("## "))
    assert first_heading == "## Start here"
    assert access.r_lines() in card and access.python_lines() in card
    assert "Parquet is a compressed file format" in card
    for word in ("**Excel:**", "**SPSS:**", "**Stata:**", "**R:**", "**Python:**"):
        assert word in card
    assert "https://doi.org/10.5281/zenodo.24487868 (all versions)" in card
    assert 'revision="v0.2.0"' in card
    lic = (pack / "LICENSES.md").read_text()
    assert "## The easy-access files" in lic
    meta = card.split("---\n", 2)[1]
    bad = meta.replace("path: events/*.parquet", "path: csv/events.csv.gz")
    assert any("read Parquet only" in p for p in release.card_metadata_problems(f"---\n{bad}---\n"))


def test_a_version_before_the_layer_has_none_and_needs_none(tmp_path: Path):
    old = build(tmp_path, version="0.1.0")
    m = manifest_of(old)
    assert "access_files" not in m and not (old / access.START_HERE).exists()
    assert release.check_pack(old) == []
    card = (old / "README.md").read_text()
    assert (
        "## Start here" not in card
        and "## The easy-access files" not in (old / "LICENSES.md").read_text()
    )


def test_a_layered_version_without_its_card_section_fails(pack: Path):
    card = (pack / "README.md").read_text().replace("## Start here", "## Begin here")
    (pack / "README.md").write_text(card)
    assert any("no 'Start here' section" in p for p in release.check_pack(pack))


def test_the_kaggle_folder_carries_the_layer_flat_and_unzipped(pack: Path, tmp_path: Path):
    out = tmp_path / "kaggle"
    km = release.build_kaggle(pack, out)
    names = sorted(p.name for p in out.iterdir())
    assert names[0] == access.START_HERE
    assert access.START_HERE_XLSX in names and access.CODEBOOK in names
    assert "events.csv" in names and "views_api.csv" not in names
    assert not any(n.endswith(".gz") or n.lower().startswith("readme") for n in names)
    assert release.check_kaggle(out, pack) == []
    m = manifest_of(pack)
    whole = m["access"]["csv_tables"]
    assert access.sha256(out / "events.csv") == whole["events"]["csv_sha256"]
    meta = json.loads((out / "dataset-metadata.json").read_text())
    assert meta["resources"][0]["path"] == access.START_HERE
    assert "## Start here" in meta["description"]
    assert access.r_lines(kaggle=True) in meta["description"]
    assert {e["path"] for e in km["access_files"]} <= set(names)
    # a changed copy and a stray gzipped file are caught
    (out / "series.csv").write_text("qid\n")
    (out / "stray.csv.gz").write_bytes(b"x")
    problems = release.check_kaggle(out, pack)
    assert any("series.csv differs" in p for p in problems)
    assert any("stray.csv.gz is gzipped" in p for p in problems)


def test_kaggle_leaves_out_a_plain_csv_over_the_limit(pack: Path, monkeypatch):
    m = manifest_of(pack)
    sizes = sorted(c["csv_bytes"] for c in m["access"]["csv_tables"].values())
    limit = sizes[len(sizes) // 2]
    monkeypatch.setattr(access, "CSV_MAX_BYTES", limit)
    small = {t for t, c in m["access"]["csv_tables"].items() if c["csv_bytes"] <= limit}
    on_kaggle = {n[: -len(".csv")] for n, e in access.kaggle_files(m) if e["kind"] == "table_csv"}
    assert on_kaggle == small and small != set(m["access"]["csv_tables"])
    text = access.start_here_section(m, kaggle=True)
    assert "Parquet only (over 500 MB as a CSV file)" in text
    assert "Their gzipped CSV files are on Hugging Face" in text


def test_the_join_lines_find_every_year_by_a_wildcard(tmp_path: Path):
    t = make_tables(tmp_path)
    add_older_year(t)
    pack = build(tmp_path)
    r = access.r_lines()
    assert 'Sys.glob(sprintf("csv/%s/%s-*.csv.gz", t, t))' in r
    py = access.python_lines()
    assert 'glob.glob(f"csv/{t}/{t}-*.csv.gz")' in py
    for table in ("events", "attention_summary"):
        found = sorted(p.name for p in pack.glob(f"csv/{table}/{table}-*.csv.gz"))
        assert found == [f"{table}-2025.csv.gz", f"{table}-2026.csv.gz"]
    # the Kaggle lines read one flat file per table
    assert "/kaggle/input/newsattention/events.csv" in access.r_lines(kaggle=True)
    assert pq.read_table(pack / "events").num_rows == 3


def test_the_command_line_builds_the_layer_and_prints_it(tmp_path: Path, capsys):
    t = make_tables(tmp_path)
    richer_summary(t)
    store, log = make_store(tmp_path)
    args = ["release", "build", "--version", "0.2.0", "--tables", str(t)]
    args += ["--out", str(tmp_path / "p"), "--store", str(store), "--log", str(log)]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert f"layer {access.START_HERE}" in out and "layer csv/events/events-2026.csv.gz" in out
    assert "carried over from no previous pack: 0 of 9 Parquet files" in out


def test_cells_and_types():
    t = pa.table(
        {
            "b": pa.array([True, None]),
            "l": pa.array([["x", "y"], []], pa.list_(pa.string())),
            "d": pa.array([[date(2026, 1, 2)], None], pa.list_(pa.date32())),
        }
    )
    sink = io.BytesIO()
    import pyarrow.csv as pacsv

    pacsv.write_csv(access.text_table(t), sink, write_options=access.WRITE)
    assert sink.getvalue().decode().splitlines()[1:] == ['1,"x; y","2026-01-02"', ",,"]
    assert access.type_words(pa.list_(pa.date32())).startswith("list of dates")
    assert access.type_words(pa.timestamp("s", tz="UTC")) == "date and time (UTC)"
    assert access.allowed("attention_summary", "excess_7", pa.float64()) == "any"
    assert access.version_tuple("0.2.0.dev0") == (0, 2, 0) and access.has_layer("0.2.1")
    assert not access.has_layer("0.1.0")


def test_the_workbook_refuses_what_excel_cannot_hold(tmp_path: Path):
    long = "x" * (workbook.MAX_CELL + 1)
    with pytest.raises(workbook.WorkbookError, match="more than Excel's"):
        workbook.write_workbook(tmp_path / "a.xlsx", [workbook.Sheet("S", [["h"], [long]])])
    with pytest.raises(workbook.WorkbookError, match="cannot be a sheet name"):
        workbook.write_workbook(tmp_path / "b.xlsx", [workbook.Sheet("a/b", [])])
    with pytest.raises(workbook.WorkbookError, match="same name"):
        workbook.write_workbook(
            tmp_path / "c.xlsx", [workbook.Sheet("S", []), workbook.Sheet("S", [])]
        )
    path = tmp_path / "d.xlsx"
    workbook.write_workbook(
        path, [workbook.Sheet("S", [["h", "n"], [" a\nb\x01", "3"]], numeric=frozenset({1}))]
    )
    assert workbook.read_sheet(path, "S") == [["h", "n"], [" a\nb", "3"]]
    first = path.read_bytes()
    workbook.write_workbook(
        path, [workbook.Sheet("S", [["h", "n"], [" a\nb\x01", "3"]], numeric=frozenset({1}))]
    )
    assert path.read_bytes() == first  # the same rows, the same bytes
    with pytest.raises(workbook.WorkbookError, match="no sheet named"):
        workbook.read_sheet(path, "T")
    assert workbook.column_name(0) == "A" and workbook.column_name(27) == "AB"


def test_the_tables_of_events_come_as_one_csv_file_per_year(tmp_path: Path):
    t = make_tables(tmp_path)
    add_older_year(t)
    # rows written out of order come out sorted (event, then link order)
    ep = pq.read_table(t / "event_pages" / "2026-10.parquet")
    pq.write_table(ep.take([2, 1, 0]), t / "event_pages" / "2026-10.parquet")
    pack = build(tmp_path)
    m = manifest_of(pack)
    assert release.check_pack(pack) == []
    for name in access.YEARLY:
        e25, e26 = (
            next(e for e in m["access_files"] if e["path"] == f"csv/{name}/{name}-{y}.csv.gz")
            for y in (2025, 2026)
        )
        assert e25["year"] == 2025 and e26["year"] == 2026 and e25["rows"] == 1
        assert m["access"]["csv_tables"][name]["files"] == 2
    order = [
        (r["event_id"], r["link_order"])
        for r in rows_of(pack / "csv/event_pages/event_pages-2026.csv.gz")
    ]
    assert order == [(E1, "1"), (E1, "2"), (E2, "1")]
    # Kaggle: one plain file per table, the years joined with the header once
    out = tmp_path / "kaggle"
    release.build_kaggle(pack, out)
    assert release.check_kaggle(out, pack) == []
    lines = (out / "events.csv").read_text().splitlines()
    assert lines[0].startswith('"event_id"') and sum(x.startswith('"event_id"') for x in lines) == 1
    assert [r["event_id"] for r in rows_of(out / "events.csv")] == [E0, E1, E2]
    # a yearly file holding another year's rows is caught
    m2 = manifest_of(pack)
    for f in m2["files"]:
        f["path"] = f["path"].replace("events/2025-12", "events/2026-12")
    (pack / "events" / "2025-12.parquet").rename(pack / "events" / "2026-12.parquet")
    m2["access_files"] = [
        e for e in m2["access_files"] if e["path"] != "csv/events/events-2025.csv.gz"
    ]
    (pack / "manifest.json").write_text(json.dumps(m2))
    assert any(
        "holds rows of the years [2025]" in p
        for p in access.problems(pack, m2, release.table_specs())
    )


def test_a_csv_file_with_the_same_content_is_carried_over_byte_for_byte(tmp_path: Path):
    first = build(tmp_path, version="0.2.0", name="first")
    # Recompress a file at another level, as another zlib might: same content, other bytes.
    rel = "csv/attention/attention-2026.csv.gz"
    plain = gzip.decompress((first / rel).read_bytes())
    (first / rel).write_bytes(gzip.compress(plain, compresslevel=1, mtime=0))
    m = manifest_of(first)
    for e in m["access_files"]:
        if e["path"] == rel:
            e["bytes"], e["sha256"] = (first / rel).stat().st_size, access.sha256(first / rel)
    (first / "manifest.json").write_text(json.dumps(m))
    t = tmp_path / "tables"
    second = tmp_path / "second"
    release.build_pack(t, second, "0.2.1", built_at=BUILT, previous=first)
    assert (second / rel).read_bytes() == (first / rel).read_bytes()
    m2 = manifest_of(second)
    by = {e["path"]: e for e in m2["access_files"]}
    assert by[rel]["changed_in"] == "0.2.0" and by[access.START_HERE]["changed_in"] == "0.2.0"
    assert by[access.CODEBOOK]["changed_in"] == "0.2.0"
    assert by[access.START_HERE_XLSX]["changed_in"] == "0.2.1"  # it states the version
    assert release.check_pack(second) == []


def test_a_pack_of_0_2_0_with_one_csv_file_per_table_still_checks(pack: Path, tmp_path: Path):
    """0.2.0's layout: csv/<table>.csv.gz for every table, the views left out by size."""
    m = manifest_of(pack)
    for e in m["access_files"]:
        if e["kind"] == "table_csv":
            (pack / e["path"]).unlink()
    layer = [e for e in m["access_files"] if e["kind"] != "table_csv"]
    for name, schema, lic in release.table_specs():
        if name in access.PARQUET_ONLY:
            continue
        target = pack / "csv" / f"{name}.csv.gz"
        paths = [pack / f["path"] for f in m["files"] if f["table"] == name]
        info = access.write_csv(
            target, access.text_schema(schema), access.table_batches(paths, name)
        )
        layer.append(
            {
                "path": f"csv/{name}.csv.gz", "kind": "table_csv", "rows": info["rows"],
                "bytes": info["bytes"], "sha256": info["sha256"], "license": lic,
                "table": name, "csv_bytes": info["csv_bytes"], "csv_sha256": info["csv_sha256"],
            }
        )  # fmt: skip
    m["access_files"] = layer
    big = {"rows": 3, "rows_written": 2, "bytes_written": access.CSV_MAX_BYTES + 1}
    m["access"] = {
        k: v
        for k, v in m["access"].items()
        if k not in ("csv_layout", "csv_tables", "csv_parquet_only")
    } | {"csv_left_out": {"views_api": big, "views_dp": big}}
    for f in m["files"]:
        f.pop("rows_sha256"), f.pop("changed_in")
    (pack / "manifest.json").write_text(json.dumps(m))
    assert access.expected_paths(m)[3] == "csv/events.csv.gz"
    assert release.check_pack(pack) == []
    names = [n for n, _ in access.kaggle_files(m)]
    assert "events.csv" in names and "views_api.csv" not in names
    assert "Every table also comes as one gzipped CSV file" in access.start_here_section(m)
    # a claim of the limit without the bytes to show it is refused
    m["access"]["csv_left_out"]["views_api"]["bytes_written"] = 10
    (pack / "manifest.json").write_text(json.dumps(m))
    assert any("without passing the limit" in p for p in release.check_pack(pack))
