"""The release pack, its check, the removal list, the Kaggle folder and the page checks.

Every event, title and count here is invented; nothing touches the network.
"""

from __future__ import annotations

import json
import struct
import zlib
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from newsattention import cli, cover, hfpage, release, tables
from tests.test_hfpage import FakeSession

E1, E2 = "2026-10-01-0123abcd", "2026-10-02-89abcdef"
TEXT1 = "An invented storm reaches the coast of Fakeland and closes three of its ports."
TEXT2 = "Voters in the invented republic of Nowhere choose a new council for the first time."
OCT1, OCT2 = date(2026, 10, 1), date(2026, 10, 2)


def write(path: Path, rows: dict, schema: pa.Schema) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(rows, schema=schema), path)


def make_tables(root: Path) -> Path:
    t = root / "tables"
    when = datetime(2026, 10, 3, tzinfo=timezone.utc)
    write(
        t / "events" / "2026-10.parquet",
        {
            "event_id": [E1, E2],
            "date": [OCT1, OCT2],
            "category": ["Disasters and accidents", "Politics and elections"],
            "text": [TEXT1, TEXT2],
            "portal_page": [
                "Portal:Current events/2026 October 1",
                "Portal:Current events/2026 October 2",
            ],
            "revision_id": [101, 102],
            "source_domains": [["example.com"], ["example.org"]],
            "story_titles": [["Invented storm season"], []],
            "depth": [0, 0],
            "retrieved_at": [when, when],
        },
        tables.EVENTS_SCHEMA,
    )
    write(
        t / "event_pages" / "2026-10.parquet",
        {
            "event_id": [E1, E1, E2],
            "qid": ["Q1", None, "Q2"],
            "project": ["en.wikipedia"] * 3,
            "page_id": [11, 99, 12],
            "page_title": ["Fakeland", "Invented storm of 2026", "Nowhere"],
            "link_order": [1, 2, 1],
            "in_text": [True, True, False],
            "story_level": [None, None, 1],
            "role": ["context", "event", "story"],
            "role_confidence": ["medium", "high", "low"],
        },
        tables.EVENT_PAGES_SCHEMA,
    )
    write(
        t / "pages.parquet",
        {
            "page_id": [11, 12, 99],
            "qid": ["Q1", "Q2", None],
            "title": ["Fakeland", "Nowhere", "Invented storm of 2026"],
            "created_estimate": [date(2004, 1, 1), date(2010, 1, 1), OCT1],
            "created_estimate_inside_anchors": [True, True, True],
            "moves_in_span": [1, 0, 0],
            "old_titles": [["Fake Land"], [], []],
            "move_dates": [[date(2025, 1, 1)], [], []],
        },
        tables.PAGES_SCHEMA,
    )
    n = 3
    write(
        t / "views_api" / "2026-10.parquet",
        {
            "date": [OCT1, OCT2, OCT1],
            "qid": ["Q1", "Q2", None],
            "project": ["en.wikipedia", "en.wikipedia", "en.wikipedia"],
            "country": [""] * n,
            "views": [500, 300, 40],
            "source": ["api"] * n,
            "noisy": [False] * n,
            "joined": [True, False, False],
            "page_id": [None, None, 99],
        },
        tables.VIEWS_SCHEMA,
    )
    write(
        t / "series.parquet",
        {
            "qid": ["Q1", "Q2", None, "Q1"],
            "page_id": [None, None, 99, None],
            "project": ["en.wikipedia", "en.wikipedia", "en.wikipedia", "fr.wikipedia"],
            "first_day": [date(2026, 9, 3)] * 4,
            "last_day": [OCT2] * 4,
            "joined": [True, False, False, False],
        },
        tables.SERIES_SCHEMA,
    )
    write(
        t / "views_dp" / "2026-10.parquet",
        {
            "date": [OCT1, OCT1],
            "qid": ["Q1", "Q2"],
            "project": ["en.wikipedia", "fr.wikipedia"],
            "country": ["FR", "BE"],
            "views": [120, 95],
            "source": ["dp", "dp"],
            "noisy": [True, True],
            "joined": [False, False],
            "page_id": [11, 512],
        },
        tables.VIEWS_SCHEMA,
    )
    write(
        t / "attention" / "2026-10.parquet",
        {
            "event_id": [E1, E2],
            "event_date": [OCT1, OCT2],
            "qid": ["Q1", "Q2"],
            "page_id": [None, None],
            "project": ["en.wikipedia"] * 2,
            "country": [""] * 2,
            "date": [OCT1, OCT2],
            "days_since_event": [0, 0],
            "views": [500, 300],
            "baseline": [50.0, 30.0],
            "lift": [10.0, 10.0],
            "source": ["api"] * 2,
        },
        tables.ATTENTION_SCHEMA,
    )
    summary = {name: [None, None] for name in tables.SUMMARY_SCHEMA.names}
    summary.update(
        {
            "event_id": [E1, E2],
            "event_date": [OCT1, OCT2],
            "qid": ["Q1", "Q2"],
            "project": ["en.wikipedia"] * 2,
            "baseline": [50.0, 30.0],
            "views_day0": [500, 300],
            "peak_day": [0, 0],
            "peak_views": [500, 300],
            "half_life_censored": [False, False],
            "observed_days": [2, 1],
            "joined": [True, False],
            "countries_day0": [1, 0],
            "languages_lift2": [1, 1],
        }
    )
    write(t / "attention_summary" / "2026-10.parquet", summary, tables.SUMMARY_SCHEMA)
    write(
        t / "country_status" / "2026-10.parquet",
        {
            "event_id": [E1, E2],
            "event_date": [OCT1, OCT2],
            "qid": ["Q1", "Q2"],
            "project": ["en.wikipedia", "fr.wikipedia"],
            "country": ["FR", "BE"],
            "country_status": ["appeared", "not_published"],
            "baseline_published_days": [0, 0],
            "baseline_file_days": [28, 28],
            "baseline_median": [None, None],
            "views_day0": [120, None],
            "views_day1": [None, None],
            "lift_day0": [None, None],
            "older_method_days": [0, 0],
        },
        tables.COUNTRY_SCHEMA,
    )
    return t


def make_store(root: Path) -> tuple[Path, Path]:
    store = root / "store"
    (store / "portal").mkdir(parents=True)
    (store / "portal" / "revisions.jsonl").write_text(
        json.dumps({"day": "2026-10-01", "read_at": "2026-10-03T10:00:00Z"})
        + "\n"
        + json.dumps({"day": "2026-10-02", "read_at": "2026-11-01T10:00:00Z"})
        + "\n"
    )
    log = root / "usage.csv"
    log.write_text(
        "time,method,host,path,status,bytes\n"
        "2026-10-03T10:00:01Z,GET,en.wikipedia.org,/w/api.php,200,10\n"
        "2026-10-03T10:01:00Z,GET,wikimedia.org,"
        "/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/X/daily/a/b,200,9\n"
        "2026-10-04T10:00:00Z,GET,analytics.wikimedia.org,"
        "/published/datasets/country_project_page/2026-10-01.tsv,200,99\n"
        "2026-10-05T10:00:00Z,GET,analytics.wikimedia.org,"
        "/published/datasets/country_project_page/,200,99\n"
        "2026-10-06T10:00:00Z,GET,wikimedia.org,/api/rest_v1/metrics/pageviews/per-article/x,429,0\n"
    )
    return store, log


@pytest.fixture
def pack(tmp_path: Path) -> Path:
    t = make_tables(tmp_path)
    store, log = make_store(tmp_path)
    out = tmp_path / "pack"
    release.build_pack(
        t,
        out,
        "0.1.0",
        store_root=store,
        logs=[log, tmp_path / "missing.csv"],
        code_commit="abc",
        built_at=datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc),
    )
    return out


def manifest_of(pack: Path) -> dict:
    return json.loads((pack / "manifest.json").read_text())


def rewrite(pack: Path, rel: str, table: pa.Table, update_manifest: bool = True) -> None:
    pq.write_table(table, pack / rel)
    if update_manifest:
        m = manifest_of(pack)
        for f in m["files"]:
            if f["path"] == rel:
                f["bytes"] = (pack / rel).stat().st_size
                f["sha256"] = release.sha256(pack / rel)
                f["rows"] = table.num_rows
        (pack / "manifest.json").write_text(json.dumps(m))


def test_the_pack_passes_its_check_and_leaves_the_roles_out(pack: Path):
    assert release.check_pack(pack) == []
    m = manifest_of(pack)
    assert sorted(m["tables"]) == sorted(release.SPECS)
    names = pq.read_schema(pack / "event_pages" / "2026-10.parquet").names
    assert "role" not in names and "role_confidence" not in names
    assert {"in_text", "story_level"} <= set(names)
    assert m["tables"]["events"]["license"] == release.CC_BY_SA
    assert m["tables"]["views_dp"]["license"] == release.CC0
    assert m["left_out"]["columns"] == {"event_pages": ["role", "role_confidence"]}
    assert m["sources"]["portal"] == {"first": "2026-10-03", "last": "2026-11-01"}
    assert m["sources"]["analytics_api"] == {"first": "2026-10-03", "last": "2026-10-03"}
    assert m["sources"]["country_files"] == {"first": "2026-10-04", "last": "2026-10-04"}
    assert m["facts"]["items"] == 2 and m["facts"]["articles_without_item"] == 1
    assert m["facts"]["country_status"] == {"appeared": 1, "not_published": 1}
    assert (pack / "pages" / "pages.parquet").exists()
    meta = pq.read_schema(pack / "events" / "2026-10.parquet").metadata
    assert meta[b"newsattention.credit"].decode() == release.CREDIT
    card = (pack / "README.md").read_text()
    assert card.startswith("---\nlicense:\n- cc0-1.0\n- cc-by-sa-4.0\n")
    assert "version = {0.1.0}" in card and not release._SLOT.search(card)
    assert "## Roles: left out of this release" in card
    assert hfpage.raw_tags(card) == [] and hfpage.raw_tags((pack / "LICENSES.md").read_text()) == []


def test_a_pack_is_written_once(pack: Path, tmp_path: Path):
    with pytest.raises(FileExistsError, match="move it aside"):
        release.build_pack(tmp_path / "tables", pack, "0.1.0")


def test_missing_tables_are_named(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="events"):
        release.build_pack(tmp_path / "nothing", tmp_path / "out", "0.1.0")


def test_check_fails_on_a_role_column(pack: Path):
    rel = "event_pages/2026-10.parquet"
    t = pq.read_table(pack / rel)
    t = t.append_column("role", pa.array(["event"] * t.num_rows))
    rewrite(pack, rel, t)
    assert any("'role'" in p and "do not ship" in p for p in release.check_pack(pack))


def test_check_fails_on_a_file_outside_the_manifest(pack: Path):
    (pack / "views_api" / "notes.txt").write_text("x")
    assert any("notes.txt: not in the manifest" in p for p in release.check_pack(pack))
    (pack / "views_api" / "notes.txt").unlink()
    (pack / "views_api" / "2026-10.parquet").write_bytes(b"changed")
    assert any("differs from the manifest" in p for p in release.check_pack(pack))


def test_check_fails_on_a_table_without_its_license(pack: Path):
    rel = "series/series.parquet"
    rewrite(pack, rel, pq.read_table(pack / rel).replace_schema_metadata(None))
    assert any("names no license" in p for p in release.check_pack(pack))
    m = manifest_of(pack)
    del m["tables"]["pages"]["license"]
    (pack / "manifest.json").write_text(json.dumps(m))
    assert any("pages has no license" in p for p in release.check_pack(pack))


def test_check_fails_on_event_text_in_a_cc0_table(pack: Path):
    rel = "event_pages/2026-10.parquet"
    t = pq.read_table(pack / rel)
    titles = t["page_title"].to_pylist()
    titles[0] = TEXT1
    i = t.schema.get_field_index("page_title")
    rewrite(pack, rel, t.set_column(i, t.schema.field(i), pa.array(titles)))
    assert any("holds an event's text" in p for p in release.check_pack(pack))
    titles[0] = "word " * 60
    t = pq.read_table(pack / rel)
    rewrite(pack, rel, t.set_column(i, t.schema.field(i), pa.array(titles)))
    assert any("never event text" in p for p in release.check_pack(pack))


def test_check_fails_on_a_country_row_written_as_zero(pack: Path):
    rel = "views_dp/2026-10.parquet"
    t = pq.read_table(pack / rel)
    i = t.schema.get_field_index("views")
    rewrite(pack, rel, t.set_column(i, t.schema.field(i), pa.array([0, 95])))
    assert any("below 90" in p for p in release.check_pack(pack))
    rel = "country_status/2026-10.parquet"
    t = pq.read_table(pack / rel)
    i = t.schema.get_field_index("views_day1")
    rewrite(pack, rel, t.set_column(i, t.schema.field(i), pa.array([0, None])))
    assert any("views_day1 below 90" in p for p in release.check_pack(pack))


def test_check_fails_on_a_raw_tag_and_wrong_configurations(pack: Path):
    card = (pack / "README.md").read_text()
    card = card.replace("- config_name: pages\n", "- config_name: pagez\n")
    (pack / "README.md").write_text(card + "\nWrite to <name> here.\n")
    problems = release.check_pack(pack)
    assert any("'<name>'" in p for p in problems)
    assert any("the configurations are" in p for p in problems)
    (pack / "README.md").write_text("no metadata")
    assert any("no metadata block" in p for p in release.check_pack(pack))


def test_check_without_a_manifest(tmp_path: Path):
    assert "no manifest.json" in release.check_pack(tmp_path)[0]


def test_removals_leave_the_rows_out_of_the_pack(tmp_path: Path):
    t = make_tables(tmp_path)
    removals = tmp_path / "removals.csv"
    removals.write_text(
        "kind,id,received,issue,reason\n"
        f"event,{E2},2026-11-20,7,privacy\n"
        "page,99,2026-11-21,,error\n"
    )
    out = tmp_path / "pack"
    m = release.build_pack(t, out, "0.1.0", removals=removals)
    assert m["removals"]["entries"] == 2
    assert m["tables"]["events"]["rows"] == 1
    assert m["removals"]["rows_left_out"]["event_pages"] == 2  # the event's link and the page
    assert m["tables"]["pages"]["rows"] == 2
    assert release.check_pack(out, removals) == []
    # A pack built before an entry was added fails the check once the entry is there.
    removals.write_text(removals.read_text() + "item,Q1,2026-11-22,,other\n")
    assert any("removal list names are still in it" in p for p in release.check_pack(out, removals))


def test_the_tracked_removal_list_is_empty_and_valid():
    path = Path(__file__).parent.parent / "data" / "removals.csv"
    assert release.read_removals(path) == []


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("kind,id\n", "the header must be"),
        ("kind,id,received,issue,reason\nevent,nope,2026-11-20,,privacy\n", "line 2, field id"),
        ("kind,id,received,issue,reason\nitem,42,2026-11-20,,privacy\n", "Wikidata id"),
        ("kind,id,received,issue,reason\npage,Q1,2026-11-20,,privacy\n", "whole number"),
        ("kind,id,received,issue,reason\nevent,x,2026-11-20,,because\n", "field"),
        ("kind,id,received,issue,reason\nperson,x,2026-11-20,,privacy\n", "field kind"),
    ],
)
def test_the_removal_list_is_read_strictly(tmp_path: Path, content: str, message: str):
    path = tmp_path / "removals.csv"
    path.write_text(content)
    with pytest.raises(release.RemovalListError, match=message):
        release.read_removals(path)


def test_size_category_and_fill():
    assert release.size_category(999) == "n<1K"
    assert release.size_category(242_000_000) == "100M<n<1B"
    assert release.size_category(10**11) == "n>10B"
    assert release.fill("a {{x}} b", {"x": 1}) == "a 1 b"
    with pytest.raises(KeyError, match="y"):
        release.fill("{{y}}", {})


def test_the_kaggle_folder_mirrors_the_pack(pack: Path, tmp_path: Path):
    out = tmp_path / "kaggle"
    km = release.build_kaggle(pack, out)
    assert release.check_kaggle(out, pack) == []
    assert {f["path"] for f in km["files"]} == {f"{n}.parquet" for n in release.SPECS}
    meta = json.loads((out / "dataset-metadata.json").read_text())
    assert len(meta["title"]) <= 50 and meta["licenses"] == [{"name": "CC-BY-SA-4.0"}]
    assert meta["isPrivate"] is True and meta["expectedUpdateFrequency"] == "not specified"
    assert "## How to cite" in meta["description"]
    assert cover.png_size(out / release.KAGGLE_COVER) == (560, 280)
    with pytest.raises(FileExistsError):
        release.build_kaggle(pack, out)
    (out / "stray.csv").write_text("x")
    meta["keywords"] = ["news", "made-up-tag"]
    meta["title"] = "x" * 51
    (out / "dataset-metadata.json").write_text(json.dumps(meta))
    problems = release.check_kaggle(out, pack)
    assert any("stray.csv" in p for p in problems)
    assert any("made-up-tag" in p for p in problems)
    assert any("Kaggle title: 51" in p for p in problems)


def test_kaggle_metadata_problems():
    meta = {
        "title": "NewsAttention",
        "subtitle": "short",
        "keywords": [],
        "licenses": [{"name": "CC0-1.0"}],
        "expectedUpdateFrequency": "weekly",
        "description": "no heading",
    }
    problems = release.kaggle_metadata_problems(meta)
    assert len(problems) == 4
    assert release.check_kaggle(Path("/nonexistent"), Path("/nonexistent"))[0].endswith(
        "release kaggle`."
    )


def _png_parts(data: bytes) -> tuple[bytes, bytes, bytes]:
    """A PNG file's signature, its IHDR chunk and its pixels (the IDAT data decompressed)."""
    pos, ihdr, idat = 8, b"", b""
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind, body = data[pos + 4 : pos + 8], data[pos + 8 : pos + 8 + length]
        if kind == b"IHDR":
            ihdr = body
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    return data[:8], ihdr, zlib.decompress(idat)


def test_the_cover_is_drawn_by_this_code(tmp_path: Path):
    # The pixels and the header, not the compressed bytes: another zlib (zlib-ng, say)
    # compresses the same pixels into other bytes.
    assert _png_parts(cover.render()) == _png_parts(cover.TRACKED.read_bytes())
    assert cover.png_size(cover.write_png(tmp_path / "c.png")) == (cover.WIDTH, cover.HEIGHT)
    (tmp_path / "x.png").write_bytes(b"not a png at all, not at all")
    with pytest.raises(ValueError, match="not a PNG"):
        cover.png_size(tmp_path / "x.png")


def test_the_command_line_builds_and_checks(tmp_path: Path, capsys):
    t = make_tables(tmp_path)
    store, log = make_store(tmp_path)
    removals = tmp_path / "removals.csv"
    removals.write_text("kind,id,received,issue,reason\n")
    out, kout = tmp_path / "pack", tmp_path / "kaggle"
    args = ["release", "build", "--version", "0.1.0", "--tables", str(t), "--out", str(out)]
    args += ["--removals", str(removals), "--store", str(store), "--log", str(log)]
    assert cli.main(args) == 0
    assert cli.main(["release", "kaggle", "--pack", str(out), "--out", str(kout)]) == 0
    check = ["release", "check", "--pack", str(out), "--kaggle", str(kout)]
    assert cli.main([*check, "--removals", str(removals)]) == 0
    (out / "extra.txt").write_text("x")
    assert cli.main([*check, "--removals", str(removals)]) == 1
    assert "PROBLEM: extra.txt" in capsys.readouterr().out


def test_page_commands(monkeypatch, tmp_path: Path, capsys):
    monkeypatch.setattr(hfpage, "visibility", lambda d: ("not public", 401))
    assert cli.main(["page", "visibility", "--expect", "not-public"]) == 0
    assert cli.main(["page", "visibility", "--expect", "public"]) == 1

    def fail(d):
        raise hfpage.PageCheckError("no answer")

    monkeypatch.setattr(hfpage, "visibility", fail)
    assert cli.main(["page", "visibility", "--expect", "public"]) == 2
    card = tmp_path / "README.md"
    card.write_text("# Title\n## Part\n")
    pages = iter([FakeSession(200, None, "<h1>Title</h1><h2>Part</h2>"), FakeSession(403)])
    real = hfpage.signed_out_get
    monkeypatch.setattr(hfpage, "signed_out_get", lambda url: real(url, next(pages)))
    assert cli.main(["page", "headings", "--card", str(card)]) == 0
    assert cli.main(["page", "headings", "--card", str(card)]) == 2
    monkeypatch.setattr(hfpage, "signed_out_get", fail)
    assert cli.main(["page", "headings", "--card", str(card)]) == 2
    assert "CANNOT TELL" in capsys.readouterr().out


def test_the_issue_forms_name_their_labels_and_the_answer_time():
    forms = Path(__file__).parent.parent / ".github" / "ISSUE_TEMPLATE"
    for name, label in (("correction.yml", "correction"), ("removal.yml", "removal")):
        text = (forms / name).read_text()
        assert f'labels: ["{label}"]' in text
        assert "within 14 days" in text and "docs/corrections.md" in text
    doc = (Path(__file__).parent.parent / "docs" / "corrections.md").read_text()
    assert ",".join(release.REMOVAL_FIELDS) == "kind,id,received,issue,reason"
    assert all(f"`{field}`" in doc for field in release.REMOVAL_FIELDS)


def test_the_zenodo_record_is_for_the_code_and_documents_only():
    meta = json.loads((Path(__file__).parent.parent / ".zenodo.json").read_text())
    assert meta["upload_type"] == "software" and meta["license"] == "Apache-2.0"
    assert "code and documents only, no data table" in meta["description"]
    assert {r["identifier"] for r in meta["related_identifiers"]} == {
        f"https://huggingface.co/datasets/{release.DATASET}",
        f"https://www.kaggle.com/datasets/{release.KAGGLE_ID}",
    }


def test_an_event_that_is_only_a_title_is_not_text_in_a_cc0_table(tmp_path: Path):
    tdir = make_tables(tmp_path)
    path = tdir / "events" / "2026-10.parquet"
    ev = pq.read_table(path)
    i = ev.schema.get_field_index("text")
    ev = ev.set_column(i, ev.schema.field(i), pa.array(["Invented storm of 2026", TEXT2]))
    pq.write_table(ev, path)
    out = tmp_path / "pack"
    release.build_pack(tdir, out, "0.1.0")
    assert release.check_pack(out) == []


def test_released_event_pages_validate_without_the_roles(pack: Path, tmp_path: Path):
    from newsattention.validate import validate_file

    rel = pack / "event_pages" / "2026-10.parquet"
    assert validate_file(rel).ok
    # One role column without the other is not a released file.
    t = pq.read_table(rel)
    half = tmp_path / "event_pages" / "2026-10.parquet"
    half.parent.mkdir()
    pq.write_table(t.append_column("role", pa.array(["context"] * t.num_rows)), half)
    report = validate_file(half)
    assert not report.ok and "missing: role_confidence" in report.errors[0]


def test_kaggle_settings_carry_the_visibility_and_refuse_a_mismatch(pack: Path, tmp_path: Path):
    kaggle = tmp_path / "kaggle"
    release.build_kaggle(pack, kaggle)
    meta = json.loads((kaggle / "dataset-metadata.json").read_text())
    assert (
        meta["keywords"] == list(release.KAGGLE_KEYWORDS) and "social science" in meta["keywords"]
    )
    # Kaggle's download leaves out a false isPrivate, wraps the settings in "info", and keeps a
    # tag added on the website.
    live = {"info": {k: meta[k] for k in ("title", "subtitle", "licenses")}}
    live["info"]["keywords"] = ["news", "added on the website"]
    out, problems = release.kaggle_settings(live, meta, private=False)
    assert problems == [] and out["isPrivate"] is False
    assert (
        out["keywords"][-1] == "added on the website" and out["description"] == meta["description"]
    )
    _, problems = release.kaggle_settings(live, meta, private=True)
    assert any("live settings say the dataset is public" in p for p in problems)
    live["info"]["isPrivate"] = True
    live["info"]["title"] = "Another title"
    out, problems = release.kaggle_settings(live, meta, private=True)
    assert out["isPrivate"] is True and any("live title" in p for p in problems)
    live["info"] = {**live["info"], "title": meta["title"], "licenses": [{"name": "CC0-1.0"}]}
    assert any("live license" in p for p in release.kaggle_settings(live, meta, True)[1])


def test_the_kaggle_settings_command(pack: Path, tmp_path: Path, capsys):
    kaggle = tmp_path / "kaggle"
    release.build_kaggle(pack, kaggle)
    meta = json.loads((kaggle / "dataset-metadata.json").read_text())
    live = tmp_path / "live.json"
    live.write_text(
        json.dumps({k: meta[k] for k in ("title", "subtitle", "licenses", "isPrivate")})
    )
    args = ["release", "kaggle-settings", "--kaggle", str(kaggle), "--live", str(live)]
    assert cli.main([*args, "--visibility", "public", "--out", str(tmp_path / "a")]) == 1
    assert cli.main([*args, "--visibility", "private", "--out", str(tmp_path / "b")]) == 0
    sent = json.loads((tmp_path / "b" / "dataset-metadata.json").read_text())
    assert sent["isPrivate"] is True and (tmp_path / "b" / release.KAGGLE_COVER).exists()
    assert "PROBLEM" in capsys.readouterr().out


def test_kaggle_takes_at_most_five_tags():
    assert len(release.KAGGLE_KEYWORDS) <= release.KAGGLE_MAX_TAGS
    meta = {"keywords": [*release.KAGGLE_KEYWORDS, "news"][: release.KAGGLE_MAX_TAGS + 1]}
    assert any("at most 5" in p for p in release.kaggle_metadata_problems(meta))


# --- the carry-over: a file whose rows did not change keeps its bytes -----------------------


def _build(tmp_path: Path, version: str, name: str, previous: Path | None = None) -> Path:
    out = tmp_path / name
    release.build_pack(
        tmp_path / "tables",
        out,
        version,
        built_at=datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc),
        previous=previous,
    )
    return out


def test_a_rebuild_with_the_same_rows_carries_every_parquet_file_over(tmp_path: Path):
    make_tables(tmp_path)
    first = _build(tmp_path, "0.2.0", "first")
    second = _build(tmp_path, "0.2.1", "second", previous=first)
    m1, m2 = manifest_of(first), manifest_of(second)
    assert m2["previous_version"] == "0.2.0"
    for a, b in zip(m1["files"], m2["files"], strict=True):
        assert (second / b["path"]).read_bytes() == (first / a["path"]).read_bytes()
        assert b["changed_in"] == "0.2.0" and b["rows_sha256"] == a["rows_sha256"]
        assert release.file_version(second / b["path"]) == "0.2.0"
    assert release.check_pack(second) == []
    cmp_ = release.compare_packs(second, first)
    changed = {e["path"] for e in cmp_["changed"]}
    # Only the files that state the version or the build time change.
    assert changed == {"README.md", "LICENSES.md", "manifest.json", "00_start_here_events.xlsx"}
    assert cmp_["new"] == [] and cmp_["removed"] == []
    assert cmp_["unchanged"] == cmp_["files"] - 4


def test_a_changed_month_is_written_new_and_names_the_new_version(tmp_path: Path):
    t = make_tables(tmp_path)
    first = _build(tmp_path, "0.2.0", "first")
    views = pq.read_table(t / "views_api" / "2026-10.parquet")
    more = views.set_column(4, "views", pa.array([501, 300, 40], pa.int64()))
    pq.write_table(more, t / "views_api" / "2026-10.parquet")
    second = _build(tmp_path, "0.2.1", "second", previous=first)
    by = {f["path"]: f for f in manifest_of(second)["files"]}
    assert by["views_api/2026-10.parquet"]["changed_in"] == "0.2.1"
    assert release.file_version(second / "views_api/2026-10.parquet") == "0.2.1"
    assert by["events/2026-10.parquet"]["changed_in"] == "0.2.0"
    assert release.check_pack(second) == []
    cmp_ = release.compare_packs(second, first)
    assert "views_api/2026-10.parquet" in {e["path"] for e in cmp_["changed"]}


def test_the_same_rows_with_other_metadata_are_not_carried_over(tmp_path: Path):
    make_tables(tmp_path)
    first = _build(tmp_path, "0.2.0", "first")
    rel = "series/series.parquet"
    old = pq.read_table(first / rel)
    meta = {**old.schema.metadata, b"newsattention.note": b"another note"}
    pq.write_table(old.replace_schema_metadata(meta), first / rel, compression="zstd")
    second = _build(tmp_path, "0.2.1", "second", previous=first)
    by = {f["path"]: f for f in manifest_of(second)["files"]}
    assert by[rel]["changed_in"] == "0.2.1" and by["pages/pages.parquet"]["changed_in"] == "0.2.0"
    with pytest.raises(FileNotFoundError, match="no manifest.json"):
        _build(tmp_path, "0.2.2", "third", previous=tmp_path / "nowhere")


def test_the_check_holds_each_file_to_its_version_and_rows_hash(tmp_path: Path):
    make_tables(tmp_path)
    first = _build(tmp_path, "0.2.0", "first")
    second = _build(tmp_path, "0.2.1", "second", previous=first)
    m = manifest_of(second)
    m["files"][0]["changed_in"] = "0.2.1"
    m["files"][1]["rows_sha256"] = "0" * 64
    (second / "manifest.json").write_text(json.dumps(m))
    problems = release.check_pack(second)
    assert any("the manifest says it last changed in '0.2.1'" in p for p in problems)
    assert any("rows differ from the manifest's rows hash" in p for p in problems)
    m["files"][0]["changed_in"] = "0.2.0"
    m["version"] = "0.1.9"
    (second / "manifest.json").write_text(json.dumps(m))
    assert any("after the pack's own version" in p for p in release.check_pack(second))


def test_rows_sha256_sees_the_rows_and_nothing_else():
    t = pa.table(
        {
            "s": pa.array(["a", None, "ccc", ""]),
            "n": pa.array([1, None, 3, 4], pa.int16()),
            "f": pa.array([0.5, 1.5, None, 2.0]),
            "b": pa.array([True, None, False, True]),
            "d": pa.array([date(2026, 1, 1), None, date(2026, 1, 3), date(2026, 1, 4)]),
            "ts": pa.array(
                [datetime(2026, 1, 1, tzinfo=timezone.utc)] * 4, pa.timestamp("s", "UTC")
            ),
            "l": pa.array([["x", "y"], None, [], ["z"]]),
        }
    )
    h = release.rows_sha256(t)
    # chunks, metadata and a slice's offset change nothing
    chunked = pa.Table.from_batches(t.to_batches(max_chunksize=1))
    assert release.rows_sha256(chunked) == h
    assert release.rows_sha256(t.replace_schema_metadata({b"v": b"1"})) == h
    padded = pa.concat_tables([t.slice(0, 1), t]).slice(1)
    assert release.rows_sha256(padded) == h
    # bytes under a null slot change nothing
    base = pa.array([7, 0, 9], pa.int64())
    valid = pa.array([True, False, True]).buffers()[1]
    garbage = pa.py_buffer(np.array([7, 12345, 9], dtype="<i8").tobytes())
    a = pa.Array.from_buffers(pa.int64(), 3, [valid, base.buffers()[1]], null_count=1)
    b = pa.Array.from_buffers(pa.int64(), 3, [valid, garbage], null_count=1)
    assert release.rows_sha256(pa.table({"x": a})) == release.rows_sha256(pa.table({"x": b}))
    # a value, a null, a name or a type changes the hash
    assert release.rows_sha256(t.set_column(1, "n", pa.array([1, None, 3, 5], pa.int16()))) != h
    assert release.rows_sha256(t.set_column(0, "s", pa.array(["a", "", "ccc", ""]))) != h
    assert release.rows_sha256(t.rename_columns(["s2", *t.column_names[1:]])) != h
    assert release.rows_sha256(t.set_column(1, "n", t["n"].cast(pa.int32()))) != h
    with pytest.raises(TypeError, match="no fixed layout"):
        release.rows_sha256(pa.table({"m": pa.array([{"k": 1}])}))


def test_compare_on_the_command_line(tmp_path: Path, capsys):
    make_tables(tmp_path)
    first = _build(tmp_path, "0.2.0", "first")
    args = ["release", "build", "--version", "0.2.1", "--tables", str(tmp_path / "tables")]
    args += ["--out", str(tmp_path / "second"), "--previous", str(first)]
    store, log = make_store(tmp_path)
    args += ["--store", str(store), "--log", str(log)]
    assert cli.main(args) == 0
    assert "carried over from 0.2.0: 9 of 9 Parquet files" in capsys.readouterr().out
    out = tmp_path / "cmp.json"
    cmp_ = ["release", "compare", "--pack", str(tmp_path / "second"), "--previous", str(first)]
    assert cli.main([*cmp_, "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "0.2.1 against 0.2.0: 0 files new, 4 changed" in printed
    assert json.loads(out.read_text())["upload_files"] == 4


# --- corrections ------------------------------------------------------------------------------

INVENTED = release.Correction(
    version="0.3.0",
    name="An invented correction.",
    held_by=("0.1.0", "0.2.0", "0.2.1"),
    text="Three invented days of one invented series were wrong. Use 0.3.0 or a later version.",
)
INVENTED_SECTION = (
    f"## Corrections\n\n{release.CORRECTIONS_INTRO}\n\n**An invented correction.** Corrected in "
    f"0.3.0; held by 0.1.0, 0.2.0 and 0.2.1. {INVENTED.text}\n\n## Licenses\n"
)


def test_a_correction_is_on_the_card_from_its_version_on_and_in_that_versions_manifest(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(release, "CORRECTIONS", (INVENTED,))
    make_tables(tmp_path)
    before = _build(tmp_path, "0.2.9", "before")
    carries = _build(tmp_path, "0.3.0", "carries", previous=before)
    later = _build(tmp_path, "0.3.1", "later", previous=carries)
    much_later = _build(tmp_path, "0.12.0", "much-later", previous=later)
    cards = [(p / "README.md").read_text() for p in (before, carries, later, much_later)]
    assert "\n## Corrections\n" not in cards[0] and "invented correction" not in cards[0]
    for card in cards[1:]:
        assert card.count(INVENTED_SECTION) == 1
        assert card.index("\n## Limits\n") < card.index("\n## Corrections\n")
    assert manifest_of(before)["corrections"] == []
    assert manifest_of(carries)["corrections"] == [
        {
            "version": "0.3.0",
            "name": "An invented correction.",
            "held_by": ["0.1.0", "0.2.0", "0.2.1"],
            "text": INVENTED.text,
        }
    ]
    assert manifest_of(later)["corrections"] == []
    for pack in (before, carries, later, much_later):
        assert release.check_pack(pack) == []


def test_check_fails_when_a_correction_is_missing_from_the_card_or_the_manifest(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(release, "CORRECTIONS", (INVENTED,))
    make_tables(tmp_path)
    pack = _build(tmp_path, "0.3.0", "pack")
    card = (pack / "README.md").read_text()
    (pack / "README.md").write_text(card.replace(INVENTED.text, "Something was wrong."))
    assert any("the section 'Corrections' is missing" in p for p in release.check_pack(pack))
    release.rewrite_card(pack)
    assert release.check_pack(pack) == []
    m = manifest_of(pack)
    m["corrections"] = []
    (pack / "manifest.json").write_text(json.dumps(m))
    assert any("it lists the corrections []" in p for p in release.check_pack(pack))


def test_the_corrections_of_0_3_0_name_every_version_that_held_them(tmp_path: Path):
    made = release.corrections("0.3.0")
    assert len(made) == 2 and release.corrections("0.3.1") == []
    assert release.corrections("0.3.1", earlier=True)[1:] == made
    for c in made:
        assert c.held_by == ("0.1.0", "0.2.0", "0.2.1", "0.2.2", "0.2.3")
        assert "Use 0.3.0 or a later version" in c.text
    # The card, the document and the tracked counts say the same.
    make_tables(tmp_path)
    later = _build(tmp_path, "0.3.1", "later")
    card = (later / "README.md").read_text()
    log = (Path(__file__).parent.parent / "docs" / "corrections.md").read_text()
    for c in made:
        assert c.text in card
    counts = json.loads(
        (Path(__file__).parent.parent / "docs" / "corrections-0.3.0.json").read_text()
    )
    rerun, old = counts["bot_detection_rerun"], counts["old_titles_counted_twice"]
    changed = rerun["views_api"]["all"]["overall"]
    twice = old["views_api"]["all"]["overall"]
    assert twice["views_lower_by"] == old["in_each_version"]["0.2.3"]["views_counted_twice"]
    for text, numbers in (
        (
            made[0].text,
            (
                rerun["calls"],
                changed["series_days_changed"],
                changed["series_changed"],
                changed["days_lower"],
                changed["days_higher"],
                counts["versions"]["series"],
                rerun["attention"]["rows_changed"],
                rerun["attention_summary"]["rows_changed"],
            ),
        ),
        (
            made[1].text,
            (
                twice["views_lower_by"],
                twice["series_changed"],
                twice["series_days_changed"],
                old["in_each_version"]["0.1.0"]["series"],
                old["in_each_version"]["0.1.0"]["days"],
                old["attention"]["rows_changed"],
                old["attention_summary"]["rows_changed"],
                counts["both"]["start_here"]["events_changed"],
                counts["both"]["start_here"]["events"],
            ),
        ),
    ):
        for n in numbers:
            assert f"{n:,}" in text
    for n in (changed["series_days_changed"], changed["series_changed"], twice["views_lower_by"]):
        assert f"{n:,}" in log


def test_the_zero_day_of_0_2_1_comes_first_and_older_packs_need_no_list(tmp_path: Path):
    (first,) = release.corrections("0.2.2")
    assert release.CORRECTIONS[0] is first and first.held_by == ("0.2.1",)
    dates = [c.version for c in release.CORRECTIONS]
    assert dates == sorted(dates)
    make_tables(tmp_path)
    # 0.2.2 and 0.2.3 were published before the list existed: no section, none asked for.
    for version in ("0.2.2", "0.2.3"):
        pack = _build(tmp_path, version, version)
        assert "\n## Corrections\n" not in (pack / "README.md").read_text()
        assert manifest_of(pack)["corrections"] == [] and release.check_pack(pack) == []
    later = _build(tmp_path, "0.3.1", "later")
    card = (later / "README.md").read_text()
    places = [card.index(c.text) for c in release.CORRECTIONS]
    assert len(places) == 3 and places == sorted(places)
    assert "Corrected in 0.2.2; held by 0.2.1. That version was built before" in card
    # The card, the log and the tracked counts say the same.
    docs = Path(__file__).parent.parent / "docs"
    counts = json.loads((docs / "corrections-0.2.2.json").read_text())
    series, summary = counts["series"], counts["attention_summary"]
    assert series["english"] + series["other_editions"] == series["that_end_on_the_day"]
    fixed = series["in_0.2.2"]
    assert fixed["read_again"] + fixed["end_before_the_day"] == series["that_end_on_the_day"]
    numbers = (
        series["that_end_on_the_day"],
        counts["attention"]["rows_with_0_views"],
        summary["rows_changed"],
        summary["events"],
        summary["half_life_ends_on_the_day"]["rows"],
        counts["start_here"]["events_changed"],
    )
    log = (docs / "corrections.md").read_text()
    assert first.name.rstrip(".") in log
    for n in numbers:
        assert f"{n:,}" in first.text and f"{n:,}" in log
    for n in (series["english"], series["other_editions"], *fixed.values()):
        assert str(n) in first.text or n == fixed["read_again_with_views"]


def test_the_kaggle_description_carries_the_corrections_and_stays_under_the_limit(tmp_path: Path):
    make_tables(tmp_path)
    pack, kaggle = _build(tmp_path, "0.3.1", "pack"), tmp_path / "kaggle"
    release.build_kaggle(pack, kaggle)
    assert release.check_kaggle(kaggle, pack) == []
    path = kaggle / "dataset-metadata.json"
    meta = json.loads(path.read_text())
    section = release.corrections_section("0.3.1")
    assert section + "## Licenses\n" in meta["description"]
    assert len(meta["description"]) <= release.KAGGLE_MAX_DESCRIPTION
    without = meta | {"description": meta["description"].replace(section, "")}
    problems = release.kaggle_metadata_problems(without, "0.3.1")
    assert any("the section 'Corrections' is missing" in p for p in problems)
    long = meta | {"description": meta["description"] + "x" * release.KAGGLE_MAX_DESCRIPTION}
    problems = release.kaggle_metadata_problems(long, "0.3.1")
    assert any("characters, more than 20,000" in p for p in problems)
    # A version before the list existed has no section, and none is asked for.
    old, old_kaggle = _build(tmp_path, "0.2.3", "old"), tmp_path / "old-kaggle"
    release.build_kaggle(old, old_kaggle)
    assert release.check_kaggle(old_kaggle, old) == []
