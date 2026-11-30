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
    assert sorted(paths[3:]) == sorted(f"csv/{t}.csv.gz" for t in release.SPECS)
    lic = {e["path"]: e["license"] for e in m["access_files"]}
    assert lic[access.START_HERE] == lic[access.START_HERE_XLSX] == release.CC_BY_SA
    assert (
        lic["csv/events.csv.gz"] == release.CC_BY_SA and lic["csv/views_dp.csv.gz"] == release.CC0
    )
    assert lic[access.CODEBOOK] == release.CC0
    assert m["access"]["start_here_rows"] == 2 and m["access"]["csv_left_out"] == {}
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
    views = rows_of(pack / "csv/views_api.csv.gz")
    assert views[0]["joined"] == "1" and views[0]["noisy"] == "0" and views[0]["country"] == ""
    pages = rows_of(pack / "csv/pages.csv.gz")
    assert pages[0]["old_titles"] == "Fake Land" and pages[0]["move_dates"] == "2025-01-01"
    # the same rows give the same bytes: no time in the gzip header
    raw = (pack / "csv/events.csv.gz").read_bytes()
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


def test_a_table_over_the_limit_stays_parquet_only_and_the_card_says_so(
    tmp_path: Path, monkeypatch
):
    real = access.write_csv

    def capped(target, schema, batches, limit=None):
        if target.name.startswith("views_") and limit is not None:
            for _ in batches:
                pass
            raise access.TooLarge(3, limit + 1, limit)
        return real(target, schema, batches, limit)

    monkeypatch.setattr(access, "write_csv", capped)
    pack = build(tmp_path)
    m = manifest_of(pack)
    assert set(m["access"]["csv_left_out"]) == {"views_api", "views_dp"}
    assert not (pack / "csv" / "views_api.csv.gz").exists()
    assert release.check_pack(pack) == []
    card = (pack / "README.md").read_text()
    assert "Parquet only (over 500 MB as a gzipped CSV file): `views_api` (`views_api/`)" in card
    assert "`attention` holds each event's language views on days 0 to 28" in card
    # a claim of the limit without the bytes to show it is refused
    m["access"]["csv_left_out"]["views_api"]["bytes_written"] = 10
    (pack / "manifest.json").write_text(json.dumps(m))
    assert any("without passing the limit" in p for p in release.check_pack(pack))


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
    assert "events.csv" in names and "views_api.csv" in names
    assert not any(n.endswith(".gz") or n.lower().startswith("readme") for n in names)
    assert release.check_kaggle(out, pack) == []
    m = manifest_of(pack)
    gz = {e["table"]: e for e in m["access_files"] if e["kind"] == "table_csv"}
    assert access.sha256(out / "events.csv") == gz["events"]["csv_sha256"]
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
    sizes = sorted(e["csv_bytes"] for e in m["access_files"] if e["kind"] == "table_csv")
    limit = sizes[len(sizes) // 2]
    monkeypatch.setattr(access, "CSV_MAX_BYTES", limit)
    small = {
        e["table"]
        for e in m["access_files"]
        if e["kind"] == "table_csv" and e["csv_bytes"] <= limit
    }
    on_kaggle = {n[: -len(".csv")] for n, e in access.kaggle_files(m) if e["kind"] == "table_csv"}
    assert on_kaggle == small and small != set(release.SPECS)
    text = access.start_here_section(m, kaggle=True)
    assert "Parquet only (over 500 MB as a CSV file)" in text
    assert "Their gzipped CSV files are on Hugging Face" in text


def test_the_join_lines_name_files_the_pack_holds(pack: Path):
    for line in access.r_lines().splitlines()[:2]:
        rel = line.split('"')[1]
        assert (pack / rel).exists()
    for line in access.python_lines().splitlines()[1:]:
        rel = line.split('"')[1]
        assert (pack / rel).is_dir()
    events = pq.read_table(pack / "events").num_rows
    assert events == 2


def test_the_command_line_builds_the_layer_and_prints_it(tmp_path: Path, capsys):
    t = make_tables(tmp_path)
    richer_summary(t)
    store, log = make_store(tmp_path)
    args = ["release", "build", "--version", "0.2.0", "--tables", str(t)]
    args += ["--out", str(tmp_path / "p"), "--store", str(store), "--log", str(log)]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert f"layer {access.START_HERE}" in out and "layer csv/events.csv.gz" in out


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
