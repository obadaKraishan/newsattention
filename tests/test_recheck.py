"""The recheck on invented sheets: answers only, matched through both keys, scored once."""

from __future__ import annotations

import json
import re
import zipfile

import pytest

from newsattention import cli, recheck, review

E = {
    "A": review.SheetEvent(0, "2031-03-04-aaaaaaaa", "2031-03-04", "Disasters and accidents",
                           "A magnitude 6.8 earthquake strikes the coast of Fakeland.",
                           ["Fakeland", "2031 Fakeland earthquake", "Earthquake"]),
    "B": review.SheetEvent(0, "2031-03-05-bbbbbbbb", "2031-03-05", "Armed conflicts and attacks",
                           "Otherland's army retakes Bramble.",
                           ["Fakeland–Otherland war", "Siege of Bramble (2031)"]),
    "C": review.SheetEvent(0, "2031-04-01-cccccccc", "2031-04-01", "Politics and elections",
                           "Fakeland's parliament passes a law.", ["Parliament of Fakeland"]),
    "D": review.SheetEvent(0, "2031-04-02-dddddddd", "2031-04-02", "Sports",
                           "Bramble United wins the Fakeland Cup.",
                           ["Bramble United", "2031 Fakeland Cup"]),
}  # fmt: skip
SECRET = "Zanzibarquux"
CORE = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
    'core-properties" xmlns:dcterms="http://purl.org/dc/terms/" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
    '<dcterms:modified xsi:type="dcterms:W3CDTF">{when}</dcterms:modified></cp:coreProperties>'
)


def numbered(keys):
    return [review.SheetEvent(n, *list(vars(E[k]).values())[1:]) for n, k in enumerate(keys, 1)]


def rows_of(events):
    out, r = {}, 2
    for ev in events:
        out[ev.event_id] = r
        r += len(ev.links) + 2
    return out


def write_filled(path, keys, answers, shared=False, saved=None):
    """A sheet of the events ``keys``, filled: answers maps a key to (Q1, Q2, note)."""
    events = numbered(keys)
    blank = review.write_sheet(path.with_name("blank-" + path.name), events, review.GUIDE)
    rows = rows_of(events)
    with zipfile.ZipFile(blank) as zf:
        xml = zf.read("xl/worksheets/sheet2.xml").decode()
    strings: list[str] = []
    for k, (q1, q2, note) in answers.items():
        r = rows[E[k].event_id]
        for col, value in (("G", q1), ("H", q2), ("I", note)):
            if value is None:
                continue
            if isinstance(value, int):
                cell = f'<c r="{col}{r}"><v>{value}</v></c>'
            elif shared:
                strings.append(value)
                cell = f'<c r="{col}{r}" t="s"><v>{len(strings) - 1}</v></c>'
            else:
                cell = f'<c r="{col}{r}" t="inlineStr"><is><t>{value}</t></is></c>'
            xml = re.sub(rf'<c r="{col}{r}"[^>]*/>', cell, xml)
    with zipfile.ZipFile(blank) as zin, zipfile.ZipFile(path, "w") as zout:
        for item in zin.namelist():
            zout.writestr(item, xml if item == "xl/worksheets/sheet2.xml" else zin.read(item))
        if shared:
            si = "".join(f"<si><t>{s}</t></si>" for s in strings)
            zout.writestr(
                "xl/sharedStrings.xml",
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f"{si}</sst>",
            )
        if saved:
            zout.writestr("docProps/core.xml", CORE.format(when=saved))
    blank.unlink()
    return path


@pytest.fixture
def setup(tmp_path):
    """Two first sheets (A, B and C, D), a recheck copy of C, A, D, both keys."""
    s1 = write_filled(
        tmp_path / "sheet-1.xlsx",
        ["A", "B"],
        {"A": (2, 3, f"{SECRET} is close"), "B": ("none", 1, None)},
        saved="2031-05-01T10:00:00Z",
    )
    s2 = write_filled(
        tmp_path / "sheet-2.xlsx",
        ["C", "D"],
        {"C": ("none", "none", None), "D": (1, 2, None)},
        shared=True,
        saved="2031-05-02T12:00:00Z",
    )
    name = "DO-NOT-OPEN-BEFORE-2031-05-08_recheck-3.xlsx"
    rc = write_filled(
        tmp_path / name,
        ["C", "A", "D"],
        {"C": ("none", "none", None), "A": (2, 1, None), "D": ("none", 2, f"{SECRET} again")},
        shared=True,
        saved="2031-05-09T00:00:00Z",
    )
    place = {"A": ("sheet-1.xlsx", 1), "B": ("sheet-1.xlsx", 2)}
    place |= {"C": ("sheet-2.xlsx", 1), "D": ("sheet-2.xlsx", 2)}
    weight = {"A": 10.0, "B": 10.0, "C": 30.0, "D": 50.0}
    stratum = {"A": "2031-found", "B": "2031-found", "C": "2031-not-found", "D": "2031-not-found"}
    design = {
        "events": [
            {
                "sheet": place[k][0],
                "number": place[k][1],
                "event_id": E[k].event_id,
                "stratum": stratum[k],
                "probability": 1 / weight[k],
                "weight": weight[k],
            }
            for k in "ABCD"
        ]
    }
    key = {
        "seed": 1,
        "size": 3,
        "not_before": "2031-05-08",
        "sheet": name,
        "chosen_without_answers": True,
        "events": [
            {
                "number": n,
                "event_id": E[k].event_id,
                "stratum": stratum[k],
                "first_sheet": place[k][0],
                "first_number": place[k][1],
                "links": len(E[k].links),
            }
            for n, k in enumerate("CAD", 1)
        ],
    }
    (tmp_path / "design.json").write_text(json.dumps(design))
    (tmp_path / "key.json").write_text(json.dumps(key))
    return {"first": [s1, s2], "recheck": rc, "design": design, "key": key, "dir": tmp_path}


def argv(s, out, *more):
    return [
        "review-recheck-score",
        "--first",
        *map(str, s["first"]),
        "--recheck",
        str(s["recheck"]),
        "--design",
        str(s["dir"] / "design.json"),
        "--key",
        str(s["dir"] / "key.json"),
        "--out",
        str(out),
        "--reps",
        "200",
        *more,
    ]


def test_read_answers_keeps_answers_and_note_presence_only(setup):
    for path in [*setup["first"], setup["recheck"]]:
        check = review.read_answers(path)
        assert check.ok
        assert SECRET not in repr(check.answers)
        for title in ("Fakeland", "Bramble", "earthquake", "parliament"):
            assert title not in repr(check.answers)
    first = review.read_answers(setup["first"][0]).answers
    assert first[0] == {
        "number": "1",
        "event_id": E["A"].event_id,
        "links": 3,
        "note": True,
        "Q1": 2,
        "Q2": 3,
    }
    assert first[1]["note"] is False


def test_read_answers_reports_problems_by_number(tmp_path):
    path = write_filled(tmp_path / "x.xlsx", ["A", "B"], {"A": (4, "maybe", None)})
    check = review.read_answers(path)
    assert not check.ok
    assert "event 1: Q1 must be none or a link number from 1 to 3" in check.problems
    assert "event 2: Q1 is not answered" in check.problems
    same = write_filled(tmp_path / "y.xlsx", ["B"], {"B": (1, 1, None)})
    assert "Q1 and Q2 name the same link" in review.read_answers(same).problems[0]


def test_the_command_scores_once_and_names_no_event(setup, capsys):
    out = setup["dir"] / "recheck.json"
    assert cli.main(argv(setup, out)) == 0
    printed = capsys.readouterr().out
    text = out.read_text()
    for word in (SECRET, "Fakeland", "Bramble", "aaaaaaaa", "cccccccc", "dddddddd"):
        assert word not in text and word not in printed
    r = json.loads(text)
    assert r["events"] == 3
    # Q1: A and C agree, D does not; Q2: C and D agree, A does not.
    assert r["Q1"]["fine"]["agree_events"] == 2 and r["Q2"]["fine"]["agree_events"] == 2
    assert r["Q1"]["coarse"]["agree_events"] == 2  # D: a page, then none
    assert r["Q2"]["coarse"]["agree_events"] == 3  # A: a page both times, a different one
    assert r["Q2"]["answers"]["different_pages"] == 1
    assert r["Q1"]["answers"]["page_then_none"] == 1
    # weighted: Q1 agrees on A (10) and C (30) of 90
    assert r["Q1"]["fine"]["sample_weighted_agreement"] == round(40 / 90, 4)
    assert r["notes"] == {"first_pass": 1, "second_pass": 1, "both": 0}
    assert r["gap_days"] == 6.5  # 2031-05-02T12:00 to 2031-05-09T00:00
    assert r["bootstrap"]["seed"] == 20261130 and r["bootstrap"]["reps"] == 200
    assert "Q1 fine: agreement 2 of 3" in printed
    with pytest.raises(SystemExit, match="scored once"):
        cli.main(argv(setup, out))


def test_mismatches_refuse_to_score(setup):
    design, key = setup["design"], setup["key"]
    first = [{"sheet": p.name, **a} for p in setup["first"] for a in review.read_answers(p).answers]
    second = review.read_answers(setup["recheck"]).answers
    assert len(recheck.match(design["events"], key, first, second)) == 3
    bad = json.loads(json.dumps(key))
    bad["events"][0]["number"] = 2
    with pytest.raises(ValueError, match="the copy has it as event 1"):
        recheck.match(design["events"], bad, first, second)
    bad = json.loads(json.dumps(key))
    bad["events"][1]["first_number"] = 2
    with pytest.raises(ValueError, match="the key places it on sheet-1.xlsx event 2"):
        recheck.match(design["events"], bad, first, second)
    bad = json.loads(json.dumps(key))
    bad["events"][2]["links"] = 5
    with pytest.raises(ValueError, match="2 links on the first sheet, 2 on the copy, 5 in"):
        recheck.match(design["events"], bad, first, second)
    with pytest.raises(ValueError, match="holds 2 events, its key 3"):
        recheck.match(design["events"], key, first, second[:2])
    with pytest.raises(ValueError, match="no first sheet holds this event"):
        recheck.match(design["events"], key, first[:2], second)
    with pytest.raises(ValueError, match="no entry for this event"):
        recheck.match(design["events"][:2], key, first, second)


def test_the_command_refuses_another_copy_or_an_unfinished_one(setup, tmp_path):
    other = tmp_path / "other.xlsx"
    other.write_bytes(setup["recheck"].read_bytes())
    s = dict(setup, recheck=other)
    with pytest.raises(SystemExit, match="belongs to the copy"):
        cli.main(argv(s, tmp_path / "o.json"))
    unfinished = write_filled(
        tmp_path / setup["key"]["sheet"].replace(".xlsx", "-x.xlsx"), ["C", "A", "D"], {}
    )
    key = dict(setup["key"], sheet=unfinished.name)
    (tmp_path / "key2.json").write_text(json.dumps(key))
    args = argv(dict(setup, recheck=unfinished), tmp_path / "o.json")
    args[args.index("--key") + 1] = str(tmp_path / "key2.json")
    with pytest.raises(SystemExit, match="not complete"):
        cli.main(args)


def test_saved_times_without_core_properties(tmp_path):
    path = write_filled(tmp_path / "s.xlsx", ["A"], {"A": ("none", "none", None)})
    t = review.saved_time(path)
    assert t["workbook_modified"] is None and t["file_mtime"].endswith("Z")
    assert recheck.gap_days([None], "2031-01-01T00:00:00Z") is None
    assert recheck.gap_days(["2031-01-01T00:00:00Z"], None) is None
