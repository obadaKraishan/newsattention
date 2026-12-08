"""The backfill commands end to end through the command line, on a fake server."""

from __future__ import annotations

import json
from datetime import date

from newsattention import cli, commands
from tests.test_daily import handler


def summary(text: str):
    """The JSON summary a command prints after its progress lines."""
    start = 0 if text.startswith("{") else text.rindex("\n{\n") + 1
    return json.loads(text[start:])


def run(make_client, monkeypatch, tmp_path, *argv):
    client, session = make_client(handler)
    monkeypatch.setattr(commands, "make_client", lambda args: client)
    base = ["--store", str(tmp_path / "store"), "--raw", str(tmp_path / "raw")]
    return cli.main([argv[0], *base, *argv[1:]]), session


def test_backfill_commands_in_order(make_client, monkeypatch, tmp_path, capsys):
    span = ["--start", "2025-03-18", "--end", "2025-03-19"]
    assert run(make_client, monkeypatch, tmp_path, "portal-backfill", *span)[0] == 0
    assert summary(capsys.readouterr().out)["read"] == 2
    assert run(make_client, monkeypatch, tmp_path, "reread", "--today", "2025-03-20")[0] == 0
    capsys.readouterr()
    assert run(make_client, monkeypatch, tmp_path, "reparse")[0] == 0
    assert summary(capsys.readouterr().out) == {"days": 2, "events": 2}
    out = tmp_path / "parse.json"
    assert run(make_client, monkeypatch, tmp_path, "parse-report", "--out", str(out))[0] == 0
    assert json.loads(out.read_text())["2025-03"]["events"] == 2
    capsys.readouterr()
    assert run(make_client, monkeypatch, tmp_path, "links")[0] == 0
    assert summary(capsys.readouterr().out)["titles"] == 2


def test_dp_plan_api_and_tables(make_client, monkeypatch, tmp_path, capsys):
    span = ["--start", "2025-03-19", "--end", "2025-03-19"]
    run(make_client, monkeypatch, tmp_path, "portal-backfill", *span)
    run(make_client, monkeypatch, tmp_path, "links")
    capsys.readouterr()
    assert run(make_client, monkeypatch, tmp_path, "dp-download", *span)[0] == 0
    assert summary(capsys.readouterr().out)["downloaded"] == 1
    assert run(make_client, monkeypatch, tmp_path, "dp-filter", *span)[0] == 0
    assert summary(capsys.readouterr().out)["rows"] == 2
    assert run(make_client, monkeypatch, tmp_path, "plan", *span, "--english-only")[0] == 0
    assert summary(capsys.readouterr().out)["calls"] == 1
    assert run(make_client, monkeypatch, tmp_path, "plan", *span)[0] == 0
    planned = summary(capsys.readouterr().out)
    assert planned["calls"] == 2 and planned["appended_now"] == 1
    assert run(make_client, monkeypatch, tmp_path, "api-backfill", *span)[0] == 0
    assert summary(capsys.readouterr().out)["calls"] == 2
    meta = json.loads((tmp_path / "store" / "api" / "meta.json").read_text())
    assert meta == {"full_span_end": "2025-03-19"}  # written by the first run
    report = tmp_path / "api_check.json"
    assert run(make_client, monkeypatch, tmp_path, "api-check", *span, "--out", str(report))[0] == 0
    checked = summary(capsys.readouterr().out)
    assert checked["problems"] == [] and checked["refetch"] == 0
    assert json.loads(report.read_text())["status_lines"] == 2
    (tmp_path / "store" / "api" / "status.jsonl").write_text("")
    assert run(make_client, monkeypatch, tmp_path, "api-check", *span)[0] == 1
    assert summary(capsys.readouterr().out)["refetch"] == 2


def test_plan_refuses_force(make_client, monkeypatch, tmp_path, capsys):
    span = ["--start", "2025-03-19", "--end", "2025-03-19"]
    run(make_client, monkeypatch, tmp_path, "portal-backfill", *span)
    run(make_client, monkeypatch, tmp_path, "links")
    run(make_client, monkeypatch, tmp_path, "plan", *span, "--english-only")
    try:
        run(make_client, monkeypatch, tmp_path, "plan", *span, "--force")
    except SystemExit as exc:
        assert "only ever appended" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("plan --force should refuse")


def test_daily_command(make_client, monkeypatch, tmp_path, capsys):
    out = tmp_path / "weekly" / "daily.json"
    args = ("daily", "--today", "2025-03-20", "--summary", str(out))
    assert run(make_client, monkeypatch, tmp_path, *args)[0] == 0
    assert summary(capsys.readouterr().out)["day"] == "2025-03-19"
    assert json.loads(out.read_text())["day"] == "2025-03-19"


def test_make_client_counts_the_log(tmp_path):
    log = tmp_path / "log.csv"
    log.write_text(
        "time,method,host,path,status,bytes\n"
        "2026-01-01T00:00:00.000Z,GET,en.wikipedia.org,/w/api.php,200,5\n"
        "2026-01-01T00:00:01.000Z,GET,www.wikidata.org,/w/api.php,200,5\n"
    )
    args = cli.build_parser().parse_args(
        ["links", "--log", str(log), "--since", "2025-12-31T00:00:00Z", "--cap-mediawiki", "2"]
    )
    client = commands.make_client(args)
    assert client.budget.used == {"action": 1, "wikidata": 1}
    assert client.min_interval == 0.35
    assert commands.yesterday() < date.today() or commands.yesterday() <= date.today()


def test_api_backfill_refuses_without_meta_on_an_old_store(make_client, monkeypatch, tmp_path):
    api = tmp_path / "store" / "api"
    api.mkdir(parents=True)
    (api / "plan.jsonl").write_text("")
    (api / "status.jsonl").write_text('{"plan_index": 0, "status": "ok", "days": 1}\n')
    import pytest

    with pytest.raises(SystemExit, match="meta.json is missing"):
        run(make_client, monkeypatch, tmp_path, "api-backfill", "--end", "2025-03-19")


def test_api_unpublished_records_a_past_run(tmp_path, capsys):
    import pyarrow as pa
    import pyarrow.parquet as pq

    from newsattention import backfill
    from newsattention.cli import main

    store, raw = tmp_path / "store", tmp_path / "raw"
    (raw / "api").mkdir(parents=True)
    rows = {"plan_index": [0, 1], "qid": ["Q1", "Q2"], "project": ["en.wikipedia"] * 2}
    rows |= {"title": ["A", "B"], "kind": ["current"] * 2, "views": [3, 4]}
    rows["date"] = [date(2025, 3, 19), date(2025, 3, 18)]
    pq.write_table(
        pa.table(rows, schema=backfill.API_SCHEMA), raw / "api" / "chunk-0000000.parquet"
    )
    args = ["api-unpublished", "--store", str(store), "--raw", str(raw), "--day", "2025-03-19"]
    assert main([*args, "--from", "1", "--to", "2"]) == 0
    assert '"published_through": "2025-03-18"' in capsys.readouterr().out
    assert main([*args, "--from", "0", "--to", "2"]) == 0
    assert '"recorded": null' in capsys.readouterr().out
    assert len(backfill.load_unpublished(backfill.Store(store, raw))) == 1


def test_daily_exits_with_its_own_code_when_the_day_arrived_during_the_run(
    make_client, monkeypatch, tmp_path, capsys
):
    from datetime import date as day_of

    from newsattention import backfill, daily
    from tests.test_daily import OLD_DAY, _store_with_q1, _views_three_days

    monkeypatch.setattr(backfill, "DAY_CHECK_MAX_STREAK", 0)
    _store_with_q1(tmp_path, [OLD_DAY], OLD_DAY)
    client, _ = make_client(_views_three_days(without_the_day=1))
    monkeypatch.setattr(commands, "make_client", lambda args: client)
    monkeypatch.setattr(commands, "SPAN_START", day_of(2025, 1, 1))
    summary_file = tmp_path / "daily.json"
    base = ["--store", str(tmp_path / "store"), "--raw", str(tmp_path / "raw")]
    code = cli.main(["daily", *base, "--today", "2025-03-20", "--summary", str(summary_file)])
    assert code == daily.EXIT_DAY_PARTLY_PUBLISHED == 75
    printed = capsys.readouterr()
    assert summary(printed.out)["api"]["day_check"]["verdict"] == "some"
    assert "was publishing 2025-03-19 while this run was going on" in printed.err
    assert not summary_file.exists()
    assert not backfill.unpublished_path(
        backfill.Store(tmp_path / "store", tmp_path / "raw")
    ).exists()
