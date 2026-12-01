"""The daily command against one fake server for every endpoint. All data are invented."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from newsattention import backfill, daily, tables
from newsattention.backfill import Store
from newsattention.portal import PortalPage
from tests.conftest import FakeResponse

TODAY = date(2025, 3, 20)
DAY = date(2025, 3, 19)
OLD_DAY = date(2025, 3, 12)  # 7 days before DAY: its items get a follow-up call
TEXT = "'''Sports'''\n*[[Fakeland]] wins. [https://example.com/a (X)]\n"
TEXT_NEW = "'''Sports'''\n*[[Newland]] votes. [https://example.com/b (X)]\n"
IDS = {"Fakeland": (100, "Q1"), "Newland": (200, "Q2")}


def handler(method, url, params, headers):
    if url == "https://en.wikipedia.org/w/api.php":
        if params.get("prop") == "revisions":
            pages = [
                {
                    "title": t,
                    "pageid": 5,
                    "revisions": [
                        {
                            "revid": 9,
                            "timestamp": "2025-03-20T00:00:00Z",
                            "slots": {"main": {"content": TEXT_NEW if "March 19" in t else TEXT}},
                        }
                    ],
                }
                for t in params["titles"].split("|")
            ]
            return FakeResponse(200, {"query": {"pages": pages}})
        if params.get("list") == "logevents":
            return FakeResponse(200, {"query": {"logevents": []}})
        pages = [
            {"title": t, "pageid": IDS[t][0], "pageprops": {"wikibase_item": IDS[t][1]}}
            for t in params["titles"].split("|")
        ]
        return FakeResponse(200, {"query": {"pages": pages}})
    if url == "https://de.wikipedia.org/w/api.php":
        return FakeResponse(
            200,
            {
                "query": {
                    "pages": [
                        {"pageid": 21, "title": "Neuland", "pageprops": {"wikibase_item": "Q2"}}
                    ]
                }
            },
        )
    if url.startswith("https://analytics.wikimedia.org/"):
        if method == "HEAD":
            return FakeResponse(200, headers={"Content-Length": "60"})
        return FakeResponse(
            200,
            content=(
                b"Fakeland\tFL\ten.wikipedia\t200\tNewland\tQ2\t300\n"
                b"Fakeland\tFL\tde.wikipedia\t21\tNeuland\tQ2\t150\n"
            ),
        )
    if url.startswith("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"):
        return FakeResponse(200, {"items": [{"timestamp": "2025031900", "views": 42}]})
    raise AssertionError(f"unexpected {method} {url}")


def _store_with_q1(tmp_path, days, covered_until):
    """A store whose portal days ``days`` link Fakeland (Q1), fetched up to ``covered_until``."""
    store = Store(tmp_path / "store", tmp_path / "raw")
    for d in days:
        title = f"Portal:Current events/{d.year} {d.strftime('%B')} {d.day}"
        read_at = datetime(d.year, d.month, d.day, tzinfo=timezone.utc) + timedelta(days=1)
        backfill.record_read(store, PortalPage(title, d, 5, 8, None, TEXT), "first", read_at)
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
            }
        ],
    )
    entry = {"qid": "Q1", "project": "en.wikipedia", "title": "Fakeland", "page_id": 100}
    entry |= {"rank": 0, "kind": "current"}
    backfill.append_jsonl(store.root / "api" / "plan.jsonl", [entry])
    status = {"plan_index": 0, "status": "ok", "days": 1, "first": "2025-01-01"}
    backfill.append_jsonl(
        store.root / "api" / "status.jsonl", [status | {"last": covered_until.isoformat()}]
    )
    backfill.write_json(store.root / "api" / "progress.json", {"next": 1})
    return store


def test_daily_runs_every_step(make_client, tmp_path):
    store = _store_with_q1(tmp_path, [OLD_DAY], OLD_DAY)
    client, _session = make_client(handler)
    lines: list[str] = []
    out = daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lines.append)
    assert [line.split(":")[0] for line in lines] == [
        "portal",
        "reread",
        "links",
        "moves",
        "dp",
        "api",
    ]
    assert out["portal"]["read"] == 7  # March 13 to 19: every day after the last one read
    assert out["reread"]["due"] == 1  # the 7-day re-read of March 12
    assert out["links"]["new_items"] == 1
    assert out["dp"]["download"]["downloaded"] == 15  # 14 days of retries plus the new day
    assert out["dp"]["filter"]["days"] == 15  # every file on disk, filtered again for the new item
    # New item Q2: English and German over the whole span; Q1's 7-day follow-up for its
    # March 12 event, from the day before its last fetched day.
    plan = backfill.read_jsonl(store.root / "api" / "plan.jsonl")[1:]
    assert [(p["qid"], p["project"], p.get("span_start"), p.get("span_end")) for p in plan] == [
        ("Q2", "en.wikipedia", "2025-01-01", "2025-03-19"),
        ("Q2", "de.wikipedia", "2025-01-01", "2025-03-19"),
        ("Q1", "en.wikipedia", "2025-03-11", "2025-03-19"),
    ]
    assert out["api"]["calls"] == 3
    again = daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    assert again["links"]["new_items"] == 0 and again["api"]["planned"] == 0


def test_daily_catches_up_after_missed_days(make_client, tmp_path):
    # Read up to March 5 and fetched up to March 5; the next run comes on March 20.
    read = [date(2025, 3, 1) + timedelta(days=k) for k in range(5)]
    store = _store_with_q1(tmp_path, read, date(2025, 3, 5))
    client, _ = make_client(handler)
    out = daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    assert out["portal"]["read"] == 14 and out["portal"]["from"] == "2025-03-06"
    assert out["dp"]["from"] == "2025-03-05"  # no file known yet: the last 14 days
    follow = [
        p for p in backfill.read_jsonl(store.root / "api" / "plan.jsonl") if p.get("follow_up")
    ]
    # One call for Q1 closes the gap from its earliest due event (March 1) to March 19.
    assert [(p["qid"], p["span_start"], p["span_end"]) for p in follow] == [
        ("Q1", "2025-03-01", "2025-03-19")
    ]


def test_follow_ups_due_close_the_gap_and_skip_covered_items():
    by_day = {date(2025, 3, 1): {"Q1", "Q2", "Q3"}, date(2025, 3, 15): {"Q2"}}
    covered = {
        ("Q1", "en.wikipedia"): (date(2025, 1, 1), date(2025, 3, 29)),  # reaches day 28
        ("Q2", "en.wikipedia"): (date(2025, 1, 1), date(2025, 3, 3)),
    }
    due, unseen = daily.follow_ups_due(by_day, covered, date(2025, 3, 30))
    # Q2: its March 1 event is due (day 7 and day 28 not reached); Q3 has no series.
    assert due == {"Q2": date(2025, 3, 1)} and unseen == {"Q3"}
    covered[("Q2", "en.wikipedia")] = (date(2025, 1, 1), date(2025, 2, 20))
    due, _ = daily.follow_ups_due(by_day, covered, date(2025, 3, 30))
    assert due == {"Q2": date(2025, 2, 19)}  # no gap: from the day before its last day


def test_follow_up_updates_only_its_days(tmp_path):
    plan = [
        {"qid": "Q1", "project": "en.wikipedia", "title": "T", "kind": "current"},
        {
            "qid": "Q1",
            "project": "en.wikipedia",
            "title": "T",
            "kind": "current",
            "span_start": "2025-01-03",
            "span_end": "2025-01-04",
        },
    ]
    rows = {
        "plan_index": [0, 0, 1],
        "qid": ["Q1"] * 3,
        "project": ["en.wikipedia"] * 3,
        "title": ["T"] * 3,
        "kind": ["current"] * 3,
        "date": [date(2025, 1, 1), date(2025, 1, 3), date(2025, 1, 4)],
        "views": [5, 6, 9],
    }
    pq.write_table(pa.table(rows, schema=backfill.API_SCHEMA), tmp_path / "chunk-0000000.parquet")
    bank = tables.SeriesBank(date(2025, 1, 1), date(2025, 1, 5))
    bank.load([tmp_path / "chunk-0000000.parquet"], plan)
    assert np.array_equal(bank.series[("Q1", "en.wikipedia")], [5, 0, 0, 9, 0])


def test_daily_filters_a_country_file_that_came_late(make_client, tmp_path):
    store = Store(tmp_path / "store", tmp_path / "raw")
    late = "2025-03-15"

    def first_pass(method, url, params, headers):
        if url.startswith("https://analytics.wikimedia.org/") and late in url:
            return FakeResponse(404, {})
        return handler(method, url, params, headers)

    client, _ = make_client(first_pass)
    daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    assert not store.dp_rows(date.fromisoformat(late)).exists()
    # Later the file is there; the run has no new items, so nothing is filtered again by force.
    client2, _ = make_client(handler)
    out = daily.run_daily(client2, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    assert out["links"]["new_items"] == 0 and out["dp"]["download"]["downloaded"] == 1
    assert out["dp"]["filter"]["days"] == 1
    assert pq.read_table(store.dp_rows(date.fromisoformat(late))).num_rows == 2


def test_daily_follows_up_redirect_titles_with_their_page(make_client, tmp_path):
    store = _store_with_q1(tmp_path, [OLD_DAY], OLD_DAY)
    redirect = {"qid": "Q1", "project": "en.wikipedia", "title": "Old Fakeland", "page_id": 100}
    redirect |= {"rank": 0, "kind": "redirect", "span_start": "2025-02-01"}
    backfill.append_jsonl(
        store.root / "api" / "plan.jsonl", [redirect | {"span_end": "2025-03-12"}]
    )
    client, _ = make_client(handler)
    daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    plan = backfill.read_jsonl(store.root / "api" / "plan.jsonl")
    new = [(p["title"], p["kind"], p["span_start"]) for p in plan[2:] if p["qid"] == "Q1"]
    assert new == [
        ("Fakeland", "current", "2025-03-11"),
        ("Old Fakeland", "redirect", "2025-03-11"),
    ]


def test_daily_plans_the_old_titles_of_a_new_item_that_moved(make_client, tmp_path):
    store = _store_with_q1(tmp_path, [OLD_DAY], OLD_DAY)
    move = {"logid": 1, "page_id": 200, "from_title": "Newland (old)", "from_ns": 0}
    move |= {"to_title": "Newland", "to_ns": 0, "timestamp": "2025-02-10T12:00:00Z"}
    backfill.append_jsonl(store.raw / "movelog" / "ns0" / "2025-02.jsonl", [move])
    client, _ = make_client(handler)
    daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    plan = backfill.read_jsonl(store.root / "api" / "plan.jsonl")
    old = [(p["title"], p["span_start"], p["span_end"]) for p in plan if p["kind"] == "old_title"]
    assert old == [("Newland (old)", "2025-01-01", "2025-02-10")]


def _follow_ups(store):
    plan = backfill.read_jsonl(store.root / "api" / "plan.jsonl")
    return [
        (p["qid"], p["project"], p["span_start"], p["span_end"]) for p in plan if p.get("follow_up")
    ]


def test_daily_follows_up_english_on_day_1(make_client, tmp_path):
    # An event of March 18 links Q1, whose English series stops on March 12. The run of March 20
    # fetches its day-0 and day-1 views at once; they do not wait for the 7-day follow-up.
    store = _store_with_q1(tmp_path, [date(2025, 3, 18)], date(2025, 3, 12))
    client, _ = make_client(handler)
    daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    assert _follow_ups(store) == [("Q1", "en.wikipedia", "2025-03-11", "2025-03-19")]


def test_daily_follows_up_other_languages_once_at_28_days(make_client, tmp_path):
    # Q1's events are on February 20 (day 27 is March 19) and March 18. Its English series is
    # current; its German one stops on March 5, so the run of March 20 closes the German gap
    # from the February event on. The March event's German days wait for its own day 27.
    store = _store_with_q1(tmp_path, [date(2025, 2, 20), date(2025, 3, 18)], DAY)
    german = {"qid": "Q1", "project": "de.wikipedia", "title": "Fakeland (de)", "page_id": 7}
    german |= {"rank": 1, "kind": "current"}
    backfill.append_jsonl(store.root / "api" / "plan.jsonl", [german])
    status = {"plan_index": 1, "status": "ok", "days": 1, "first": "2025-01-01"}
    backfill.append_jsonl(store.root / "api" / "status.jsonl", [status | {"last": "2025-03-05"}])
    backfill.write_json(store.root / "api" / "progress.json", {"next": 2})
    client, _ = make_client(handler)
    daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    plan = backfill.read_jsonl(store.root / "api" / "plan.jsonl")
    (de,) = [p for p in plan if p.get("follow_up")]
    assert (de["project"], de["title"], de["page_id"], de["rank"]) == (
        "de.wikipedia",
        "Fakeland (de)",
        7,
        1,
    )
    assert (de["span_start"], de["span_end"]) == ("2025-02-20", "2025-03-19")


def test_follow_ups_due_for_other_languages_at_day_27():
    by_day = {date(2025, 2, 1): {"Q1"}, date(2025, 3, 1): {"Q2"}}
    covered = {
        ("Q1", "de.wikipedia"): (date(2025, 1, 1), date(2025, 2, 10)),
        ("Q1", "fr.wikipedia"): (date(2025, 1, 1), date(2025, 2, 28)),  # reaches day 27
        ("Q2", "de.wikipedia"): (date(2025, 1, 1), date(2025, 3, 2)),  # day 27 not come yet
    }
    due = daily.other_language_follow_ups(by_day, covered, date(2025, 3, 10))
    assert due == {("Q1", "de.wikipedia"): date(2025, 2, 1)}


def test_daily_calls_english_by_title_for_an_article_with_no_item(make_client, tmp_path):
    # Newland, linked on March 19, is an article with no Wikidata item: it gets an English call
    # by title over the whole span, under its page id, and is not planned again the next time.
    def no_item(method, url, params, headers):
        if url == "https://en.wikipedia.org/w/api.php" and params.get("prop") == "pageprops":
            pages = []
            for t in params["titles"].split("|"):
                page = {"title": t, "pageid": IDS[t][0]}
                if t != "Newland":
                    page["pageprops"] = {"wikibase_item": IDS[t][1]}
                pages.append(page)
            return FakeResponse(200, {"query": {"pages": pages}})
        return handler(method, url, params, headers)

    store = _store_with_q1(tmp_path, [OLD_DAY], OLD_DAY)
    client, _ = make_client(no_item)
    out = daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    plan = backfill.read_jsonl(store.root / "api" / "plan.jsonl")
    itemless = [
        (p["qid"], p["project"], p["title"], p["page_id"], p["span_start"], p["span_end"])
        for p in plan
        if p.get("qid") is None
    ]
    assert itemless == [(None, "en.wikipedia", "Newland", 200, "2025-01-01", "2025-03-19")]
    assert out["links"]["no_item"] == 1
    covered = backfill.coverage(
        plan, backfill.read_jsonl(store.root / "api" / "status.jsonl"), None, date(2025, 1, 1)
    )
    assert covered[("page:200", "en.wikipedia")] == (date(2025, 1, 1), DAY)
    again = daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    assert again["api"]["planned"] == 0


def _views_up_to(published: bool):
    """The fake server, with per-article views up to the asked end, or the day before it."""

    def views(method, url, params, headers):
        if url.startswith("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"):
            s = url.rsplit("/", 1)[1][:8]  # the last day asked, YYYYMMDD
            end = date(int(s[:4]), int(s[4:6]), int(s[6:8]))
            last = end if published else end - timedelta(days=1)
            return FakeResponse(200, {"items": [{"timestamp": f"{last:%Y%m%d}00", "views": 7}]})
        return handler(method, url, params, headers)

    return views


def test_daily_records_days_the_api_had_not_published(make_client, tmp_path):
    store = _store_with_q1(tmp_path, [OLD_DAY], OLD_DAY)
    client, _ = make_client(_views_up_to(published=False))
    lines: list[str] = []
    out = daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lines.append)
    early = out["api"]["unpublished"]
    assert (early["plan_from"], early["plan_to"]) == (1, 4)  # the three calls of this run
    assert (early["asked_through"], early["published_through"]) == ("2025-03-19", "2025-03-18")
    assert "published only up to 2025-03-18" in lines[-1]
    assert backfill.load_unpublished(store) == [early]
    plan = backfill.read_jsonl(store.root / "api" / "plan.jsonl")
    statuses = backfill.read_jsonl(store.root / "api" / "status.jsonl")
    covered = backfill.coverage(
        plan, statuses, None, date(2025, 1, 1), backfill.load_unpublished(store)
    )
    # The status lines still say March 19; the record caps the series at March 18.
    assert {s["last"] for s in statuses[1:]} == {"2025-03-19"}
    assert covered[("Q1", "en.wikipedia")][1] == date(2025, 3, 18)
    assert covered[("Q2", "en.wikipedia")][1] == date(2025, 3, 18)
    # Once the API has published the day, Q1's 7-day follow-up (due March 19) is asked again.
    client, _ = make_client(_views_up_to(published=True))
    again = daily.run_daily(client, store, TODAY, date(2025, 1, 1), say=lambda m: None)
    assert again["api"]["unpublished"] is None
    plan = backfill.read_jsonl(store.root / "api" / "plan.jsonl")[4:]
    assert [(p["qid"], p["span_start"], p["span_end"]) for p in plan] == [
        ("Q1", "2025-03-12", "2025-03-19")
    ]
    covered = backfill.coverage(
        backfill.read_jsonl(store.root / "api" / "plan.jsonl"),
        backfill.read_jsonl(store.root / "api" / "status.jsonl"),
        None,
        date(2025, 1, 1),
        backfill.load_unpublished(store),
    )
    assert covered[("Q1", "en.wikipedia")][1] == DAY
