"""Review sheets for checking, by hand, which link is each event's own article.

A sheet is an ``.xlsx`` workbook written with the standard library: a "Guide" tab and an
"Events" tab. Each event takes a block of rows: a first row with its number, date, category
and text, and two dropdowns, then one row per link with its number and its title, which opens
the article on Wikipedia. The dropdowns ask "Which link is the article about this event
itself?" and "Which link is the article about the larger story?", each with "none" and the
link numbers. The event id sits in a hidden column so a filled sheet can be read back.

The sheet is blind: it shows nothing the rule chose and no page views, and the links keep
the order in which the event's text and headings link them.

:func:`check_sheet` reads a filled sheet back (as Excel, LibreOffice, Numbers or Google Sheets
save it) and reports what is missing or invalid by event number, never by title.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

Q1 = "Which link is the article about this event itself?"
Q2 = "Which link is the article about the larger story?"
NONE = "none"
HEADERS = [
    "No.",
    "Date",
    "Category",
    "Event",
    "Link",
    "Article (opens Wikipedia)",
    f"Q1. {Q1}",
    f"Q2. {Q2}",
    "Notes (optional)",
    "id",
]
COLUMNS = "ABCDEFGHIJ"
WIDTHS = [5, 11, 18, 60, 5, 45, 22, 22, 30, 4]

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


GUIDE = [
    "How to fill in this sheet (about 40 minutes for 50 events)",
    "Each block on the Events tab is one event from Wikipedia's Current Events Portal: its date, "
    "its category and its text, then its links, numbered. Click a title to open the article. "
    "For each event, answer the two yellow cells from their dropdowns.",
    "Q1. Which link is the article about this event itself? Choose the article whose subject is "
    "this specific happening: this attack, this earthquake, this election, this court ruling. It "
    "is often new, and its title often names the place and the year. Choose none if no link is "
    "about the event itself, which is common.",
    "Q2. Which link is the article about the larger story? Choose the article about the ongoing "
    "story that this event is one development of: a war, a crisis, a campaign, a series of "
    "protests, a long trial. Choose none if there is no such link. One article cannot answer both "
    "questions.",
    "Everything else is background: a country, a city, a person, a party, a company, a general "
    "topic. Background links are never the answer to either question.",
    "Example 1 (invented). 'A magnitude 6.8 earthquake strikes the coast of Fakeland, killing 40 "
    "people.' Links: 1 Fakeland, 2 2031 Fakeland earthquake, 3 Earthquake. Q1 = 2, Q2 = none.",
    "Example 2 (invented). Under the heading 'Fakeland-Otherland war': 'Otherland's army retakes "
    "the town of Bramble after a two-week siege.' Links: 1 Fakeland-Otherland war, 2 Otherland, "
    "3 Bramble, 4 Siege of Bramble. Q1 = 4, Q2 = 1.",
    "Example 3 (invented). 'Fakeland's parliament passes a law raising the minimum wage.' Links: "
    "1 Parliament of Fakeland, 2 Minimum wage. Q1 = none, Q2 = none: both are background.",
    "When you are unsure: choose none and write a short note in the Notes column (for example "
    "'2 is close but covers the whole week of storms'). A note helps more than a guess. You "
    "do not need to read the articles in full; the title and its first lines are enough.",
    "Do not change the layout: do not insert or delete rows or columns, and keep the file as "
    ".xlsx. You can stop and come back at any time.",
]


@dataclass(frozen=True)
class SheetEvent:
    """One event as the sheet shows it: no rule output, no page views."""

    number: int
    event_id: str
    date: str
    category: str
    text: str
    links: Sequence[str]  # article titles, in link order (1 is the first)


def article_url(title: str) -> str:
    return "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"), safe="()_,'-.:!*;@~")


def _cell(ref: str, value: Any, style: int = 0) -> str:
    s = f' s="{style}"' if style else ""
    if value is None or value == "":
        return f'<c r="{ref}"{s}/>' if style else ""
    if isinstance(value, int):
        return f'<c r="{ref}"{s}><v>{value}</v></c>'
    text = escape(str(value))
    space = ' xml:space="preserve"' if text != text.strip() or "\n" in text else ""
    return f'<c r="{ref}"{s} t="inlineStr"><is><t{space}>{text}</t></is></c>'


def _row(number: int, cells: Iterable[str], height: float | None = None) -> str:
    ht = f' ht="{height}" customHeight="1"' if height else ""
    return f'<row r="{number}"{ht}>{"".join(cells)}</row>'


# Styles: 0 default, 1 bold header, 2 wrapped top-aligned text, 3 hyperlink, 4 answer cell.
_TOP = '<alignment wrapText="1" vertical="top"/>'
STYLES = "".join(
    [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>',
        '<font><b/><sz val="11"/><name val="Calibri"/></font>',
        '<font><u/><color rgb="FF0563C1"/><sz val="11"/><name val="Calibri"/></font></fonts>',
        '<fills count="3"><fill><patternFill patternType="none"/></fill>',
        '<fill><patternFill patternType="gray125"/></fill>',
        '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF2CC"/>',
        '<bgColor indexed="64"/></patternFill></fill></fills>',
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>',
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>',
        '</cellStyleXfs><cellXfs count="5">',
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>',
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" ',
        f'applyAlignment="1">{_TOP}</xf>',
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" ',
        f'applyAlignment="1">{_TOP}</xf>',
        '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>',
        '<xf numFmtId="0" fontId="0" fillId="2" borderId="0" xfId="0" applyFill="1" ',
        'applyAlignment="1"><alignment vertical="top"/></xf>',
        '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/>',
        "</cellStyles></styleSheet>",
    ]
)


def _guide_sheet(lines: Sequence[str]) -> str:
    rows = [
        _row(i + 1, [_cell(f"A{i + 1}", line, 1 if i == 0 else 2)]) for i, line in enumerate(lines)
    ]
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<cols><col min="1" max="1" width="110" customWidth="1"/></cols>'
        f"<sheetData>{''.join(rows)}</sheetData></worksheet>"
    )


def _events_sheet(events: Sequence[SheetEvent]) -> tuple[str, list[str]]:
    rows = [_row(1, [_cell(f"{c}1", h, 1) for c, h in zip(COLUMNS, HEADERS, strict=True)], 45)]
    validations: list[str] = []
    links: list[tuple[str, str]] = []
    r = 2
    for ev in events:
        choices = ",".join([NONE, *(str(k) for k in range(1, len(ev.links) + 1))])
        rows.append(
            _row(
                r,
                [
                    _cell(f"A{r}", ev.number, 2),
                    _cell(f"B{r}", ev.date, 2),
                    _cell(f"C{r}", ev.category, 2),
                    _cell(f"D{r}", ev.text, 2),
                    _cell(f"G{r}", None, 4),
                    _cell(f"H{r}", None, 4),
                    _cell(f"I{r}", None, 2),
                    _cell(f"J{r}", ev.event_id),
                ],
            )
        )
        for ref in (f"G{r}", f"H{r}"):
            validations.append(
                f'<dataValidation type="list" allowBlank="1" showErrorMessage="1" '
                f'errorTitle="Choose from the list" error="Choose none or a link number." '
                f'sqref="{ref}"><formula1>"{choices}"</formula1></dataValidation>'
            )
        for k, title in enumerate(ev.links, 1):
            r += 1
            rows.append(_row(r, [_cell(f"E{r}", k), _cell(f"F{r}", title, 3)]))
            links.append((f"F{r}", article_url(title)))
        r += 2  # one blank row between events
    hidden = ' hidden="1"'
    cols = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"{hidden if i == 10 else ""}/>'
        for i, w in enumerate(WIDTHS, 1)
    )
    hyper = "".join(
        f'<hyperlink ref="{ref}" r:id="rId{i}"/>' for i, (ref, _) in enumerate(links, 1)
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'xmlns:r="{REL_NS}">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
        'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        f"<cols>{cols}</cols><sheetData>{''.join(rows)}</sheetData>"
        f'<dataValidations count="{len(validations)}">{"".join(validations)}</dataValidations>'
        f"<hyperlinks>{hyper}</hyperlinks></worksheet>"
    )
    rels = [
        f'<Relationship Id="rId{i}" Type="{REL_NS}/hyperlink" Target="{escape(url)}" '
        'TargetMode="External"/>'
        for i, (_, url) in enumerate(links, 1)
    ]
    return xml, rels


def write_sheet(path: Path | str, events: Sequence[SheetEvent], guide: Sequence[str]) -> Path:
    """Write one review workbook (a "Guide" tab and an "Events" tab)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    events_xml, link_rels = _events_sheet(events)
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>'
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{PKG_REL_NS}">'
            f'<Relationship Id="rId1" Type="{REL_NS}/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'xmlns:r="{REL_NS}"><bookViews><workbookView activeTab="1"/></bookViews><sheets>'
            '<sheet name="Guide" sheetId="1" r:id="rId1"/>'
            '<sheet name="Events" sheetId="2" r:id="rId2"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{PKG_REL_NS}">'
            f'<Relationship Id="rId1" Type="{REL_NS}/worksheet" Target="worksheets/sheet1.xml"/>'
            f'<Relationship Id="rId2" Type="{REL_NS}/worksheet" Target="worksheets/sheet2.xml"/>'
            f'<Relationship Id="rId3" Type="{REL_NS}/styles" Target="styles.xml"/>'
            "</Relationships>"
        ),
        "xl/styles.xml": STYLES,
        "xl/worksheets/sheet1.xml": _guide_sheet(guide),
        "xl/worksheets/sheet2.xml": events_xml,
        "xl/worksheets/_rels/sheet2.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{PKG_REL_NS}">{"".join(link_rels)}</Relationships>'
        ),
    }
    tmp = path.with_name(path.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    tmp.replace(path)
    return path


# Reading a filled sheet back ----------------------------------------------------------------


def _col_row(ref: str) -> tuple[str, int]:
    m = re.match(r"([A-Z]+)(\d+)$", ref)
    if not m:
        raise ValueError(f"unexpected cell reference {ref!r}")
    return m.group(1), int(m.group(2))


def _events_part(zf: zipfile.ZipFile) -> str:
    """The worksheet named "Events" (whatever the program that saved it called the file)."""
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    targets = {r.get("Id"): r.get("Target", "") for r in rels}
    for sheet in wb.iter(f"{{{NS['m']}}}sheet"):
        if sheet.get("name") == "Events":
            target = targets[sheet.get(f"{{{REL_NS}}}id")].lstrip("/")
            return target if target.startswith("xl/") else f"xl/{target}"
    raise ValueError('the workbook has no tab named "Events"')


def read_cells(path: Path | str) -> dict[tuple[str, int], str]:
    """Every non-empty cell of the "Events" tab as text, by (column, row)."""
    with zipfile.ZipFile(path) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.iter(f"{{{NS['m']}}}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        sheet = ET.fromstring(zf.read(_events_part(zf)))
    out: dict[tuple[str, int], str] = {}
    for c in sheet.iter(f"{{{NS['m']}}}c"):
        kind = c.get("t")
        if kind == "inlineStr":
            value = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t"))
        else:
            v = c.find("m:v", NS)
            if v is None or v.text is None:
                continue
            value = shared[int(v.text)] if kind == "s" else v.text
        value = value.strip()
        if value:
            out[_col_row(c.get("r", ""))] = value
    return out


def _event_blocks(cells: dict[tuple[str, int], str]) -> list[tuple[int, int]]:
    """(first row, row after the block) of each event on the Events tab."""
    starts = sorted(r for (c, r) in cells if c == "A" and r > 1)
    end = max((rr for _, rr in cells), default=1) + 1
    return [(r, starts[i + 1] if i + 1 < len(starts) else end) for i, r in enumerate(starts)]


def sheet_links(path: Path | str) -> dict[str, list[str]]:
    """Each event's link titles as the sheet shows them, by event id (no answer is read)."""
    cells = read_cells(path)
    out: dict[str, list[str]] = {}
    for r, nxt in _event_blocks(cells):
        rows = sorted(rr for (c, rr) in cells if c == "E" and r < rr < nxt)
        out[cells.get(("J", r), f"row {r}")] = [cells.get(("F", rr), "") for rr in rows]
    return out


def _as_choice(value: str | None) -> str | int | None:
    if value is None:
        return None
    v = value.strip().lower()
    if v == NONE:
        return NONE
    try:
        number = float(v)
    except ValueError:
        return value
    return int(number) if number.is_integer() else value


@dataclass
class SheetCheck:
    """What a filled sheet holds, and what is missing or invalid (no titles)."""

    events: int = 0
    complete: int = 0
    answers: list[dict[str, Any]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems and self.complete == self.events


def check_sheet(path: Path | str) -> SheetCheck:
    """Read a filled sheet back: two valid answers for every event, or what is wrong."""
    cells = read_cells(path)
    out = SheetCheck()
    for r, nxt in _event_blocks(cells):
        n_links = sum(1 for (c, rr) in cells if c == "E" and r < rr < nxt)
        number = cells[("A", r)]
        out.events += 1
        answer: dict[str, Any] = {"number": number, "event_id": cells.get(("J", r))}
        fine = True
        for col, name in (("G", "Q1"), ("H", "Q2")):
            raw = cells.get((col, r))
            choice = _as_choice(raw)
            if choice is None:
                out.problems.append(f"event {number}: {name} is not answered")
                fine = False
            elif choice != NONE and not (isinstance(choice, int) and 1 <= choice <= n_links):
                out.problems.append(
                    f"event {number}: {name} must be none or a link number from 1 to {n_links}"
                )
                fine = False
            answer[name] = choice
        if fine and answer["Q1"] != NONE and answer["Q1"] == answer["Q2"]:
            out.problems.append(
                f"event {number}: Q1 and Q2 name the same link; one article cannot be both"
            )
            fine = False
        if answer["event_id"] is None:
            out.problems.append(f"event {number}: its hidden id is missing; was a column deleted?")
            fine = False
        answer["notes"] = cells.get(("I", r), "")
        out.complete += fine
        out.answers.append(answer)
    if not out.events:
        out.problems.append("no events found on the Events tab")
    return out


# Reading the answers only ---------------------------------------------------------------------

#: The columns :func:`read_answers` keeps: the event number, the link numbers, the two answers
#: and the hidden id. The notes column (I) is read only as "a note exists" or not.
ANSWER_COLUMNS = frozenset({"A", "E", "G", "H", "J"})
NOTE_COLUMN = "I"


def _iter_cells(zf: zipfile.ZipFile, part: str) -> Iterable[ET.Element]:
    """The cells of a worksheet, one at a time, each cleared after use."""
    with zf.open(part) as fh:
        for _, elem in ET.iterparse(fh, events=("end",)):
            if elem.tag == f"{{{NS['m']}}}c":
                yield elem
                elem.clear()


def _shared_strings(zf: zipfile.ZipFile, wanted: set[int], notes: set[int]) -> dict[int, Any]:
    """Only the shared strings at ``wanted`` (as text) and ``notes`` (as "non-blank" only)."""
    out: dict[int, Any] = {}
    if "xl/sharedStrings.xml" not in zf.namelist() or not (wanted or notes):
        return out
    index = 0
    with zf.open("xl/sharedStrings.xml") as fh:
        for _, elem in ET.iterparse(fh, events=("end",)):
            if elem.tag != f"{{{NS['m']}}}si":
                continue
            if index in wanted or index in notes:
                text = "".join(t.text or "" for t in elem.iter(f"{{{NS['m']}}}t"))
                out[index] = bool(text.strip()) if index in notes else text
                del text
            elem.clear()
            index += 1
    return out


def read_answers(path: Path | str) -> SheetCheck:
    """The answers of a filled sheet and nothing else: each event's number, hidden id, number of
    links, Q1, Q2 and whether a note exists (``note``, a bool). The event text, the titles and
    a note's words are never kept; the checks are those of :func:`check_sheet`."""
    with zipfile.ZipFile(path) as zf:
        values: dict[tuple[str, int], str] = {}
        shared_at: dict[tuple[str, int], int] = {}
        note_rows: set[int] = set()
        note_shared: dict[int, int] = {}
        for c in _iter_cells(zf, _events_part(zf)):
            col, row = _col_row(c.get("r", ""))
            if col not in ANSWER_COLUMNS and col != NOTE_COLUMN:
                continue
            kind = c.get("t")
            if kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t"))
                if col == NOTE_COLUMN:
                    if text.strip():
                        note_rows.add(row)
                elif text.strip():
                    values[(col, row)] = text.strip()
                del text
                continue
            v = c.find("m:v", NS)
            if v is None or v.text is None:
                continue
            if kind == "s":
                if col == NOTE_COLUMN:
                    note_shared[row] = int(v.text)
                else:
                    shared_at[(col, row)] = int(v.text)
            elif col == NOTE_COLUMN:
                if v.text.strip():
                    note_rows.add(row)
            elif v.text.strip():
                values[(col, row)] = v.text.strip()
        strings = _shared_strings(zf, set(shared_at.values()), set(note_shared.values()))
    for ref, i in shared_at.items():
        text = str(strings.get(i, "")).strip()
        if text:
            values[ref] = text
    note_rows |= {row for row, i in note_shared.items() if strings.get(i) is True}

    out = SheetCheck()
    for r, nxt in _event_blocks(values):
        n_links = sum(1 for (c, rr) in values if c == "E" and r < rr < nxt)
        number = values[("A", r)]
        out.events += 1
        answer: dict[str, Any] = {
            "number": number,
            "event_id": values.get(("J", r)),
            "links": n_links,
            "note": r in note_rows,
        }
        fine = True
        for col, name in (("G", "Q1"), ("H", "Q2")):
            choice = _as_choice(values.get((col, r)))
            if choice is None:
                out.problems.append(f"event {number}: {name} is not answered")
                fine = False
            elif choice != NONE and not (isinstance(choice, int) and 1 <= choice <= n_links):
                out.problems.append(
                    f"event {number}: {name} must be none or a link number from 1 to {n_links}"
                )
                fine = False
            answer[name] = choice
        if fine and answer["Q1"] != NONE and answer["Q1"] == answer["Q2"]:
            out.problems.append(
                f"event {number}: Q1 and Q2 name the same link; one article cannot be both"
            )
            fine = False
        if answer["event_id"] is None:
            out.problems.append(f"event {number}: its hidden id is missing; was a column deleted?")
            fine = False
        out.complete += fine
        out.answers.append(answer)
    if not out.events:
        out.problems.append("no events found on the Events tab")
    return out


def saved_time(path: Path | str) -> dict[str, str | None]:
    """When the workbook was last saved, as the program that saved it recorded it
    (``docProps/core.xml``, ``dcterms:modified``), and the file's own modification time as a
    second, weaker record. No cell is read."""
    from datetime import datetime, timezone

    path = Path(path)
    modified = None
    with zipfile.ZipFile(path) as zf:
        if "docProps/core.xml" in zf.namelist():
            root = ET.fromstring(zf.read("docProps/core.xml"))
            for elem in root.iter("{http://purl.org/dc/terms/}modified"):
                modified = (elem.text or "").strip() or None
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return {
        "workbook_modified": modified,
        "file_mtime": mtime.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


# Drawing the sample ---------------------------------------------------------------------------

YEAR_SIZES = {2023: 38, 2024: 38, 2025: 37, 2026: 37}


@dataclass(frozen=True)
class Draw:
    """One event drawn for the review, with its stratum and its chance of being drawn.

    A stratum is a year and whether the rule found an ``event`` page for the event
    (``2024-found``, ``2024-not-found``). ``stratum_size`` events of the frame are in it and
    ``stratum_drawn`` of them were drawn at random, so each had the same chance,
    ``probability``; ``weight`` (its inverse) is how many frame events the drawn one stands for.
    """

    event_id: str
    year: int
    found: bool
    stratum: str
    stratum_size: int
    stratum_drawn: int

    @property
    def probability(self) -> float:
        return self.stratum_drawn / self.stratum_size

    @property
    def weight(self) -> float:
        return self.stratum_size / self.stratum_drawn


def stratum_of(year: int, found: bool) -> str:
    return f"{year}-{'found' if found else 'not-found'}"


def frame_digest(found: dict[str, bool], exclude: Iterable[str] = ()) -> str:
    """SHA-256 of the sampling frame (event ids and their stratum flag), to check a redraw."""
    import hashlib

    skip = set(exclude)
    lines = (f"{e}\t{int(found[e])}\n" for e in sorted(found) if e not in skip)
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def draw_design(
    found: dict[str, bool],
    seed: int,
    year_sizes: dict[int, int] | None = None,
    exclude: Iterable[str] = (),
) -> list[Draw]:
    """The seeded, stratified draw, in random order (see :func:`draw_sample`)."""
    import random

    rng = random.Random(seed)
    sizes = year_sizes or YEAR_SIZES
    skip = set(exclude)
    chosen: list[Draw] = []
    for year, size in sorted(sizes.items()):
        pool = sorted(e for e in found if e.startswith(f"{year}-") and e not in skip)
        yes = [e for e in pool if found[e]]
        no = [e for e in pool if not found[e]]
        n_yes = size // 2 + (size % 2 if year % 2 == 0 else 0)
        n_no = size - n_yes
        if len(yes) < n_yes or len(no) < n_no:
            raise ValueError(f"{year}: too few events to sample ({len(yes)} found, {len(no)} not)")
        for flag, members, n in ((True, yes, n_yes), (False, no, n_no)):
            chosen += [
                Draw(e, year, flag, stratum_of(year, flag), len(members), n)
                for e in rng.sample(members, n)
            ]
    rng.shuffle(chosen)
    return chosen


def draw_sample(
    found: dict[str, bool],
    seed: int,
    year_sizes: dict[int, int] | None = None,
    exclude: Iterable[str] = (),
) -> list[str]:
    """Event ids, seeded: spread over the years, half where the rule found an event page.

    ``found`` maps every eligible event id (``YYYY-MM-DD-...``) to whether the rule gives it an
    ``event`` page. Within a year the larger half goes to "found" in even years and to "not
    found" in odd years, so the two strata are even over the whole sample. The result is in
    random order. The same ``found``, ``seed`` and ``exclude`` always give the same draw.
    """
    return [d.event_id for d in draw_design(found, seed, year_sizes, exclude)]


def split(ids: Sequence[str], size: int = 50) -> list[list[str]]:
    return [list(ids[i : i + size]) for i in range(0, len(ids), size)]


# The recheck copy ----------------------------------------------------------------------------


def recheck_guide(not_before: str, size: int) -> list[str]:
    """The guide of the recheck copy: the same instructions, with its own first line."""
    first = (
        f"Second pass, on or after {not_before}: {size} events you have seen before, in a new "
        f"order (about {round(size * 0.8)} minutes). Please answer without looking at your first "
        "sheets or notes: this copy measures how often two passes agree."
    )
    return [first, *GUIDE[1:]]


def recheck_allocation(strata: Sequence[dict[str, Any]], size: int) -> dict[str, int]:
    """Events per stratum for the recheck copy, in proportion to the events drawn in each.

    Largest remainder: each stratum gets the whole part of its share, and the events left go
    to the largest remainders (ties by stratum name). No answer is used.
    """
    total = sum(int(s["drawn"]) for s in strata)
    if size > total:
        raise ValueError(f"a recheck of {size} events is larger than the sample of {total}")
    quota = {s["stratum"]: size * int(s["drawn"]) / total for s in strata}
    alloc = {k: int(q) for k, q in quota.items()}
    left = size - sum(alloc.values())
    for k in sorted(quota, key=lambda k: (-(quota[k] - alloc[k]), k))[:left]:
        alloc[k] += 1
    return alloc


def draw_recheck(
    events: Sequence[dict[str, Any]], alloc: dict[str, int], seed: int
) -> list[dict[str, Any]]:
    """The recheck events: a seeded draw within each stratum, then a new random order."""
    import random

    rng = random.Random(seed)
    chosen: list[dict[str, Any]] = []
    for stratum in sorted(alloc):
        members = sorted(
            (e for e in events if e["stratum"] == stratum), key=lambda e: e["event_id"]
        )
        if len(members) < alloc[stratum]:
            raise ValueError(f"stratum {stratum} has {len(members)} events, {alloc[stratum]} asked")
        chosen += rng.sample(members, alloc[stratum])
    rng.shuffle(chosen)
    return chosen
