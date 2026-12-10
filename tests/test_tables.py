"""Table builders on an invented store: events, pages, country rows and API chunks."""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from newsattention import backfill, measures, tables
from newsattention.backfill import Store
from newsattention.portal import PortalPage
from newsattention.validate import validate_file

START = date(2025, 1, 1)
EVENT_DAY = date(2025, 2, 5)
LAST = date(2025, 2, 20)
TEXT = "'''Sports'''\n*[[Made-up Cup]]\n**[[Fakeland]] wins. [https://example.com/a (X)]\n"


def test_summary_from_array_matches_measures():
    rng = random.Random(3)
    for _ in range(50):
        n = 70
        arr = np.array([rng.choice([0, 5, 20, 100, 400]) for _ in range(n)], dtype=np.int64)
        event = START + timedelta(days=rng.randint(20, 60))
        last = START + timedelta(days=rng.randint(30, n - 1))
        series = {START + timedelta(days=i): int(arr[i]) for i in range(n)}
        series = {d: v for d, v in series.items() if d <= last}
        expect = measures.summarize(series, event, last)
        got = tables.summary_from_array(arr, START, event, last)
        if event > last:
            assert got.observed_days == 0 and got.views_day0 is None
            continue
        assert got == expect


def test_series_bank_joins_moved_titles(tmp_path):
    plan = [
        {"qid": "Q1", "project": "en.wikipedia", "title": "New", "kind": "current"},
        {"qid": "Q2", "project": "de.wikipedia", "title": "Zwei", "kind": "current"},
        {
            "qid": "Q1",
            "project": "en.wikipedia",
            "title": "Old",
            "kind": "old_title",
            "span_start": "2025-01-01",
            "span_end": "2025-01-03",
        },
    ]
    rows = {
        "plan_index": [0, 0, 1, 2, 2, 2],
        "qid": ["Q1", "Q1", "Q2", "Q1", "Q1", "Q1"],
        "project": ["en.wikipedia"] * 2 + ["de.wikipedia"] + ["en.wikipedia"] * 3,
        "title": ["New", "New", "Zwei", "Old", "Old", "Old"],
        "kind": ["current", "current", "current", "old_title", "old_title", "old_title"],
        "date": [
            date(2025, 1, 3),
            date(2025, 1, 4),
            date(2025, 1, 2),
            date(2025, 1, 1),
            date(2025, 1, 2),
            date(2025, 1, 3),
        ],
        "views": [10, 20, 7, 100, 90, 30],
    }
    pq.write_table(pa.table(rows, schema=backfill.API_SCHEMA), tmp_path / "chunk-0000000.parquet")
    pq.write_table(
        pa.table({k: [] for k in rows}, schema=backfill.API_SCHEMA),
        tmp_path / "chunk-0000003.parquet",
    )
    bank = tables.SeriesBank(START, date(2025, 1, 5))
    bank.load(sorted(tmp_path.glob("chunk-*.parquet")), plan)
    assert list(bank.series[("Q1", "en.wikipedia")]) == [100, 90, 40, 20, 0]
    assert bank.joined == {("Q1", "en.wikipedia")}
    assert bank.as_dict(("Q2", "de.wikipedia"), date(2025, 1, 3)) == {
        date(2025, 1, 1): 0,
        date(2025, 1, 2): 7,
        date(2025, 1, 3): 0,
    }
    out = tables.write_views_api(bank, tmp_path / "tables", say=lambda m: None)
    assert out == {"views_api": 5, "series": 2, "joined": 1}
    assert validate_file(tmp_path / "tables" / "views_api" / "2025-01.parquet").ok


def make_store(tmp_path) -> Store:
    store = Store(tmp_path / "store", tmp_path / "raw")
    title = "Portal:Current events/2025 February 5"
    page = PortalPage(title, EVENT_DAY, 9, 5, "2025-02-06T00:00:00Z", TEXT)
    backfill.record_read(store, page, "first", datetime(2025, 2, 21, tzinfo=timezone.utc))
    backfill.append_jsonl(
        store.resolved,
        [
            {
                "linked_title": "Fakeland",
                "title": "Fakeland",
                "page_id": 100,
                "qid": "Q1",
                "redirected": False,
                "resolved_at": "x",
            },
            {
                "linked_title": "Made-up Cup",
                "title": "Made-up Cup",
                "page_id": 200,
                "qid": "Q2",
                "redirected": False,
                "resolved_at": "x",
            },
        ],
    )
    backfill.append_jsonl(
        store.anchors,
        [
            {"page_id": 50, "first_revision": "2020-01-01T00:00:00Z"},
            {"page_id": 300, "first_revision": "2025-01-01T00:00:00Z"},
        ],
    )
    moves = store.raw / "movelog" / "ns0"
    moves.mkdir(parents=True)
    (moves / "2025-01.jsonl").write_text(
        json.dumps(
            {
                "logid": 1,
                "page_id": 200,
                "from_title": "Made-up Cup (2025)",
                "from_ns": 0,
                "to_title": "Made-up Cup",
                "to_ns": 0,
                "timestamp": "2025-01-10T00:00:00Z",
            }
        )
        + "\n"
    )
    # Country rows: FL published every day for Q1 (tracked); OL only on the event day (appeared).
    for k in range(-30, 3):
        day = EVENT_DAY + timedelta(days=k)
        cols = {
            "date": [day],
            "qid": ["Q1"],
            "project": ["en.wikipedia"],
            "page_id": [100],
            "country": ["FL"],
            "views": [800 if k == 0 else 200],
        }
        if k == 0:
            for name, value in (
                ("date", day),
                ("qid", "Q1"),
                ("project", "en.wikipedia"),
                ("page_id", 100),
                ("country", "OL"),
                ("views", 300),
            ):
                cols[name].append(value)
            # A second page of the same item on the same day: the larger count is kept.
            for name, value in (
                ("date", day),
                ("qid", "Q1"),
                ("project", "en.wikipedia"),
                ("page_id", 101),
                ("country", "FL"),
                ("views", 120),
            ):
                cols[name].append(value)
        path = store.dp_rows(day)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.table(cols, schema=backfill.DP_SCHEMA), path)
        backfill.append_jsonl(store.coverage, [{"day": day.isoformat(), "status": "on_disk"}])
    return store


def test_build_everything_on_a_tiny_store(tmp_path):
    store = make_store(tmp_path)
    out = tmp_path / "tables"
    assert tables.build_events(store, out) == {"events": 1, "event_pages": 2}
    assert tables.build_pages(store, out, START, LAST) == {"pages": 2, "moved": 1}
    pages = pq.read_table(out / "pages.parquet").to_pylist()
    assert pages[1]["old_titles"] == ["Made-up Cup (2025)"]
    assert tables.build_views_dp(store, out, say=lambda m: None)["views_dp"] == 35
    bank = tables.SeriesBank(START, LAST)
    n = bank.n
    arr = np.full(n, 50, dtype=np.int64)
    arr[(EVENT_DAY - START).days] = 500
    bank.series[("Q1", "en.wikipedia")] = arr
    bank.series[("Q1", "de.wikipedia")] = np.full(n, 5, dtype=np.int64)
    totals = tables.build_attention(store, out, bank, LAST, say=lambda m: None)
    assert totals == {"attention": 32, "attention_summary": 2, "country_status": 2}
    summary = pq.read_table(out / "attention_summary" / "2025-02.parquet").to_pylist()
    en = next(r for r in summary if r["project"] == "en.wikipedia")
    assert en["lift_day0"] == 10.0 and en["countries_day0"] == 2 and en["languages_lift2"] == 1
    de = next(r for r in summary if r["project"] == "de.wikipedia")
    assert de["lift_day0"] is None  # baseline 5 is under the floor
    status = {
        r["country"]: r
        for r in pq.read_table(out / "country_status" / "2025-02.parquet").to_pylist()
    }
    assert status["FL"]["country_status"] == "tracked" and status["FL"]["lift_day0"] == 4.0
    assert (
        status["FL"]["baseline_file_days"] == 28 and status["FL"]["baseline_published_days"] == 28
    )
    assert status["OL"]["country_status"] == "appeared"
    roles_out = tables.build_roles(store, out, say=lambda m: None)
    assert sum(roles_out["roles"].values()) == 2
    for path in sorted(out.rglob("*.parquet")):
        report = validate_file(path)
        assert report.ok, (path, report.errors)


def test_older_method_days():
    assert tables.older_method("US", date(2023, 5, 1))
    assert not tables.older_method("US", date(2023, 10, 1))
    assert tables.older_method("FR", date(2023, 11, 13))
    assert not tables.older_method("FR", date(2023, 11, 14))


def test_older_method_pairs_need_the_data_to_agree(tmp_path):
    store = Store(tmp_path / "store", tmp_path / "raw")
    backfill.append_jsonl(
        store.root / "dp" / "filter_stats.jsonl",
        [
            {"day": "2023-05-01", "countries_min_450_or_more": ["US", "TV"]},
            {"day": "2023-05-02", "countries_min_450_or_more": []},
            {"day": "2023-11-13", "countries_min_450_or_more": ["FR"]},
        ],
    )
    assert tables.older_method_pairs(store) == {
        (date(2023, 5, 1), "US"),
        (date(2023, 11, 13), "FR"),
    }


def test_pages_leave_out_titles_no_current_event_links(tmp_path):
    store = make_store(tmp_path)
    backfill.append_jsonl(
        store.resolved,
        [
            {
                "linked_title": "Unlinked Place",
                "title": "Unlinked Place",
                "page_id": 999,
                "qid": "Q999",
                "redirected": False,
                "resolved_at": "x",
            }
        ],
    )
    out = tmp_path / "tables"
    assert tables.build_pages(store, out, START, LAST)["pages"] == 2
    assert 999 not in pq.read_table(out / "pages.parquet")["page_id"].to_pylist()


def test_summaries_stop_at_the_last_fetched_day(tmp_path):
    store = make_store(tmp_path)
    out = tmp_path / "tables"
    tables.build_events(store, out)
    tables.build_views_dp(store, out, say=lambda m: None)
    bank = tables.SeriesBank(START, LAST)
    bank.series[("Q1", "en.wikipedia")] = np.full(bank.n, 50, dtype=np.int64)
    # Fetched only up to two days after the event: later days are unknown, not zero.
    bank.covered = {("Q1", "en.wikipedia"): (START, EVENT_DAY + timedelta(days=2))}
    tables.build_attention(store, out, bank, LAST, say=lambda m: None)
    summary = pq.read_table(out / "attention_summary" / "2025-02.parquet").to_pylist()[0]
    assert summary["observed_days"] == 3  # not 16 (to the table's last day)
    assert tables.write_series(bank, out, LAST) == {"series_rows": 1}
    row = pq.read_table(out / "series.parquet").to_pylist()[0]
    assert row["last_day"] == EVENT_DAY + timedelta(days=2)
    assert validate_file(out / "series.parquet").ok


def test_coverage_from_status_lines():
    plan = [
        {"qid": "Q1", "project": "en.wikipedia", "title": "A", "kind": "current"},
        {"qid": "Q1", "project": "en.wikipedia", "title": "Old A", "kind": "old_title"},
        {"qid": "Q1", "project": "en.wikipedia", "title": "A", "kind": "current"}
        | {"span_start": "2025-02-01", "span_end": "2025-02-20"},
        {"qid": "Q2", "project": "en.wikipedia", "title": "B", "kind": "current"},
        {"qid": "Q3", "project": "en.wikipedia", "title": "C", "kind": "current"},
    ]
    statuses = [
        {"plan_index": 0, "status": "ok", "days": 3},  # written before spans were recorded
        {"plan_index": 1, "status": "ok", "days": 3, "first": "2025-01-01", "last": "2025-03-01"},
        {"plan_index": 2, "status": "ok", "days": 3, "first": "2025-02-01", "last": "2025-02-20"},
        {"plan_index": 3, "status": "no views", "days": 0},
        {"plan_index": 4, "status": "error 500"},
    ]
    got = backfill.coverage(plan, statuses, date(2025, 2, 10), START)
    assert got == {
        ("Q1", "en.wikipedia"): (START, date(2025, 2, 20)),
        ("Q2", "en.wikipedia"): (START, date(2025, 2, 10)),
    }
    import pytest

    with pytest.raises(ValueError, match="meta.json is missing"):
        backfill.coverage(plan, statuses, None, START)


def test_coverage_caps_calls_made_before_the_api_published():
    plan = [
        {"qid": "Q1", "project": "en.wikipedia", "title": "A", "kind": "current"},
        {"qid": "Q2", "project": "en.wikipedia", "title": "B", "kind": "current"},
        {"qid": "Q3", "project": "de.wikipedia", "title": "C", "kind": "current"},
    ]
    statuses = [
        {"plan_index": 0, "status": "ok", "days": 3, "first": "2025-01-01", "last": "2025-02-20"},
        {"plan_index": 1, "status": "ok", "days": 3, "first": "2025-01-01", "last": "2025-02-20"},
        {"plan_index": 2, "status": "ok", "days": 0, "first": "2025-02-20", "last": "2025-02-20"},
    ]
    early = [{"plan_from": 1, "plan_to": 3, "published_through": "2025-02-19"}]
    got = backfill.coverage(plan, statuses, None, START, early)
    assert got == {
        ("Q1", "en.wikipedia"): (START, date(2025, 2, 20)),  # outside the record
        ("Q2", "en.wikipedia"): (START, date(2025, 2, 19)),
    }  # Q3 asked for no published day: not fetched at all
    assert backfill.coverage(plan, statuses, None, START)[("Q2", "en.wikipedia")][1] == date(
        2025, 2, 20
    )


def _chunk(store, first, rows):
    folder = store.raw / "api"
    folder.mkdir(parents=True, exist_ok=True)
    cols = {name: [] for name in backfill.API_SCHEMA.names}
    for j, d in rows:
        for name, value in zip(cols, (j, "Q1", "en.wikipedia", "A", "current", d, 5), strict=True):
            cols[name].append(value)
    pq.write_table(
        pa.table(cols, schema=backfill.API_SCHEMA), folder / f"chunk-{first:07d}.parquet"
    )


def test_record_unpublished_reads_only_the_calls_of_the_run(tmp_path):
    store = Store(tmp_path / "store", tmp_path / "raw")
    day = date(2025, 3, 19)
    _chunk(store, 0, [(0, day), (1, day - timedelta(days=3))])  # call 0 is an earlier run's
    _chunk(store, 2, [(2, day - timedelta(days=1)), (3, day - timedelta(days=2))])
    (store.raw / "api" / "chunk-0000002.parquet.part").write_bytes(b"")  # never read
    assert backfill.record_unpublished(store, 4, 4, day) is None  # no call made
    rec = backfill.record_unpublished(store, 1, 4, day)
    assert rec is not None
    assert (rec["plan_from"], rec["plan_to"]) == (1, 4)
    assert (rec["asked_through"], rec["published_through"]) == ("2025-03-19", "2025-03-18")
    assert backfill.load_unpublished(store) == [rec]
    assert backfill.record_unpublished(store, 0, 4, day) is None  # call 0 reached the day
    # Calls that returned no row at all: the day before is taken as the last published.
    none = backfill.record_unpublished(store, 4, 6, day)
    assert none is not None and none["published_through"] == "2025-03-18"
    assert len(backfill.load_unpublished(store)) == 2


def test_review_sheets_command_writes_blind_sheets_and_a_separate_key(tmp_path, monkeypatch):
    from newsattention import cli, review

    store = make_store(tmp_path)
    out = tmp_path / "tables"
    tables.build_events(store, out)
    tables.build_pages(store, out, START, LAST)
    tables.build_views_dp(store, out, say=lambda m: None)
    bank = tables.SeriesBank(START, LAST)
    bank.series[("Q1", "en.wikipedia")] = np.full(bank.n, 50, dtype=np.int64)
    tables.build_attention(store, out, bank, LAST, say=lambda m: None)
    monkeypatch.setattr(review, "YEAR_SIZES", {2025: 1})
    key = tmp_path / "key" / "answer_key.json"
    design = tmp_path / "key" / "sample_design.json"
    sheets = tmp_path / "sheets"
    argv = ["review-sheets", "--store", str(store.root), "--raw", str(store.raw)]
    argv += ["--tables", str(out), "--out", str(sheets), "--key", str(key)]
    argv += ["--design", str(design), "--through", LAST.isoformat()]
    assert cli.main(argv) == 0
    plan = json.loads(design.read_text())
    (stratum,) = plan["strata"]
    assert stratum["stratum"] == "2025-not-found" and stratum["drawn"] == 1
    assert stratum["probability"] == 1 / stratum["size"] and plan["frame"]["events"] >= 1
    assert plan["events"][0]["stratum"] == "2025-not-found"
    assert plan["events"][0]["probability"] == stratum["probability"]
    assert plan["items_with_classes"] == 0 and len(plan["frame"]["digest_sha256"]) == 64
    import pytest

    with pytest.raises(SystemExit, match="already holds 1 review sheet"):
        cli.main(argv)
    assert sorted(p.name for p in sheets.iterdir()) == ["guide.md", "sheet-1.xlsx"]
    roles_argv = [
        "roles",
        "--store",
        str(store.root),
        "--raw",
        str(store.raw),
        "--tables",
        str(out),
    ]
    assert cli.main(roles_argv) == 0
    assert (out / "roles_summary.json").exists()
    entry = json.loads(key.read_text())["events"][0]
    assert entry["sheet"] == "sheet-1.xlsx" and entry["Q1"] in ("none", 1, 2)
    check = review.check_sheet(sheets / "sheet-1.xlsx")
    assert check.events == 1 and check.answers[0]["event_id"] == entry["event_id"]


def test_an_article_with_no_item_has_views_under_its_page_id(tmp_path):
    # "Made-up Cup" (page 200) has no Wikidata item: its English views are fetched by title and
    # appear in every table under its page id, with an empty qid.
    store = make_store(tmp_path)
    rows = backfill.read_jsonl(store.resolved)
    store.resolved.write_text(
        "".join(json.dumps({**r, "qid": None if r["page_id"] == 200 else r["qid"]}) + "\n" for r in rows)
    )  # fmt: skip
    out = tmp_path / "tables"
    tables.build_events(store, out)
    tables.build_pages(store, out, START, LAST)
    tables.build_views_dp(store, out, say=lambda m: None)
    plan = [
        {"qid": "Q1", "project": "en.wikipedia", "title": "Fakeland", "page_id": 100},
        {"qid": None, "project": "en.wikipedia", "title": "Made-up Cup", "page_id": 200},
    ]
    plan = [p | {"rank": 0, "kind": "current"} for p in plan]
    days = [START + timedelta(days=k) for k in range((LAST - START).days + 1)]
    chunk = {
        "plan_index": [0] * len(days) + [1] * len(days),
        "qid": ["Q1"] * len(days) + [None] * len(days),
        "project": ["en.wikipedia"] * (2 * len(days)),
        "title": ["Fakeland"] * len(days) + ["Made-up Cup"] * len(days),
        "kind": ["current"] * (2 * len(days)),
        "date": days + days,
        "views": [50] * len(days) + [900 if d == EVENT_DAY else 30 for d in days],
    }
    path = tmp_path / "chunk-0000000.parquet"
    pq.write_table(pa.table(chunk, schema=backfill.API_SCHEMA), path)
    bank = tables.SeriesBank(START, LAST)
    bank.load([path], plan)
    assert set(bank.series) == {("Q1", "en.wikipedia"), ("page:200", "en.wikipedia")}
    tables.write_views_api(bank, out, say=lambda m: None)
    tables.write_series(bank, out, LAST)
    tables.build_attention(store, out, bank, LAST, say=lambda m: None)
    views = pq.read_table(out / "views_api" / "2025-02.parquet").to_pylist()
    assert {(r["qid"], r["page_id"]) for r in views} == {("Q1", None), (None, 200)}
    series = pq.read_table(out / "series.parquet").to_pylist()
    assert {(r["qid"], r["page_id"]) for r in series} == {("Q1", None), (None, 200)}
    summary = pq.read_table(out / "attention_summary" / "2025-02.parquet").to_pylist()
    cup = next(r for r in summary if r["page_id"] == 200)
    assert cup["qid"] is None and cup["lift_day0"] == 30.0
    attention = pq.read_table(out / "attention" / "2025-02.parquet").to_pylist()
    assert {r["page_id"] for r in attention} == {None, 200}
    tables.build_roles(store, out, say=lambda m: None)
    for p in sorted(out.rglob("*.parquet")):
        report = validate_file(p)
        assert report.ok, (p, report.errors)


def test_roles_read_tables_built_before_page_ids(tmp_path):
    # Summaries written before articles with no item had views have no page_id column.
    store = make_store(tmp_path)
    out = tmp_path / "tables"
    tables.build_events(store, out)
    tables.build_pages(store, out, START, LAST)
    tables.build_views_dp(store, out, say=lambda m: None)
    bank = tables.SeriesBank(START, LAST)
    bank.series[("Q1", "en.wikipedia")] = np.full(bank.n, 50, dtype=np.int64)
    tables.build_attention(store, out, bank, LAST, say=lambda m: None)
    path = out / "attention_summary" / "2025-02.parquet"
    pq.write_table(pq.read_table(path).drop(["page_id"]), path)
    _, all_roles, _ = tables.compute_roles(store, out)
    assert len(next(iter(all_roles.values()))) == 2


def test_record_unpublished_partial_records_a_range_in_which_some_calls_got_the_day(tmp_path):
    store = Store(tmp_path / "store", tmp_path / "raw")
    day = date(2025, 3, 19)
    _chunk(
        store, 0, [(0, day - timedelta(days=1)), (1, day), (2, day), (3, day - timedelta(days=2))]
    )
    assert backfill.record_unpublished(store, 0, 4, day) is None
    rec = backfill.record_unpublished(store, 0, 4, day, partial=True)
    assert rec is not None
    assert (rec["published_through"], rec["partial"], rec["calls_with_the_day"]) == (
        "2025-03-18",
        True,
        2,
    )
    # A range where no call got the day is recorded as before, with or without the option.
    plain = backfill.record_unpublished(store, 3, 4, day, partial=True)
    assert plain is not None and "partial" not in plain
    assert plain["published_through"] == "2025-03-17"
