"""Data workbooks (.xlsx) for the release's easy-access layer, written and read with the
standard library.

:func:`write_workbook` writes sheets of plain rows: text as inline strings, the cells of the
columns named numeric as numbers (written with the same digits as the CSV file), an empty cell
left out. The first row of a data sheet is a bold, frozen header. The same rows give the same
bytes (fixed times inside the zip file). Excel's limits are checked before anything is written:
1,048,576 rows a sheet and 32,767 characters a cell.

:func:`read_sheet` reads one sheet back as text, row by row, for the release check. It reads
only workbooks this module wrote.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
#: Excel's limits: rows in a sheet, characters in a cell, characters in a sheet name.
MAX_ROWS = 1_048_576
MAX_CELL = 32_767
MAX_SHEET_NAME = 31
_FIXED_TIME = (1980, 1, 1, 0, 0, 0)
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


class WorkbookError(ValueError):
    """The rows cannot be written within Excel's limits, or the file is not one of ours."""


@dataclass(frozen=True)
class Sheet:
    """One sheet: its rows (cells as text, ``None`` or ``""`` for an empty cell), the indexes of
    the columns whose cells are numbers, and whether the first row is a header."""

    name: str
    rows: Iterable[Sequence[str | None]]
    numeric: frozenset[int] = field(default_factory=frozenset)
    header: bool = True
    widths: tuple[float, ...] = ()
    wrap: bool = False


def column_name(index: int) -> str:
    """The spreadsheet column of a 0-based index: 0 is A, 26 is AA."""
    name = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def clean(text: str) -> str:
    """The text without the characters an XML file cannot hold."""
    return _NOT_XML.sub("", text)


def _text_cell(ref: str, text: str, style: int) -> str:
    clean = _NOT_XML.sub("", text)
    space = ' xml:space="preserve"' if clean != clean.strip() or "\n" in clean else ""
    s = f' s="{style}"' if style else ""
    return f'<c r="{ref}"{s} t="inlineStr"><is><t{space}>{escape(clean)}</t></is></c>'


def _sheet_xml(sheet: Sheet, sheet_no: int) -> tuple[str, int]:
    rows_xml: list[str] = []
    n = 0
    for r, row in enumerate(sheet.rows, 1):
        if r > MAX_ROWS:
            raise WorkbookError(f"sheet {sheet.name!r}: more than {MAX_ROWS:,} rows")
        cells = []
        for i, value in enumerate(row):
            if value is None or value == "":
                continue
            if len(value) > MAX_CELL:
                raise WorkbookError(
                    f"sheet {sheet.name!r} row {r} column {column_name(i)}: {len(value):,} "
                    f"characters, more than Excel's {MAX_CELL:,}"
                )
            ref = f"{column_name(i)}{r}"
            head = sheet.header and r == 1
            if i in sheet.numeric and not head:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                cells.append(_text_cell(ref, value, 1 if head else (2 if sheet.wrap else 0)))
        rows_xml.append(f'<row r="{r}">{"".join(cells)}</row>')
        n = r
    view = (
        '<sheetViews><sheetView workbookViewId="0"'
        + (' tabSelected="1"' if sheet_no == 1 else "")
        + (
            '><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            "</sheetView></sheetViews>"
            if sheet.header
            else "/></sheetViews>"
        )
    )
    cols = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(sheet.widths, 1)
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{MAIN}" xmlns:r="{REL}">{view}'
        + (f"<cols>{cols}</cols>" if cols else "")
        + f"<sheetData>{''.join(rows_xml)}</sheetData></worksheet>"
    )
    return xml, n


STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<styleSheet xmlns="{MAIN}">'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1">'
    '<alignment wrapText="1" vertical="top"/></xf></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
)


def write_workbook(path: Path | str, sheets: Sequence[Sheet]) -> dict[str, int]:
    """Write the workbook; returns the rows written per sheet (the header included)."""
    path = Path(path)
    names = [s.name for s in sheets]
    for name in names:
        if not 1 <= len(name) <= MAX_SHEET_NAME or re.search(r"[\[\]:*?/\\]", name):
            raise WorkbookError(f"{name!r} cannot be a sheet name")
    if len(set(names)) != len(names):
        raise WorkbookError("two sheets have the same name")
    parts: dict[str, str] = {}
    counts: dict[str, int] = {}
    for k, sheet in enumerate(sheets, 1):
        parts[f"xl/worksheets/sheet{k}.xml"], counts[sheet.name] = _sheet_xml(sheet, k)
    sheet_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{k}.xml" ContentType="{sheet_type}"/>'
        for k in range(1, len(sheets) + 1)
    )
    parts["[Content_Types].xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        f"{overrides}"
        '<Override PartName="/xl/styles.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>'
    )
    parts["_rels/.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL}">'
        f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    entries = "".join(
        f'<sheet name={quoteattr(s.name)} sheetId="{k}" r:id="rId{k}"/>'
        for k, s in enumerate(sheets, 1)
    )
    parts["xl/workbook.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><bookViews><workbookView activeTab="0"/>'
        f"</bookViews><sheets>{entries}</sheets></workbook>"
    )
    rels = "".join(
        f'<Relationship Id="rId{k}" Type="{REL}/worksheet" Target="worksheets/sheet{k}.xml"/>'
        for k in range(1, len(sheets) + 1)
    )
    n = len(sheets) + 1
    parts["xl/_rels/workbook.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{PKG_REL}">{rels}'
        f'<Relationship Id="rId{n}" Type="{REL}/styles" Target="styles.xml"/></Relationships>'
    )
    parts["xl/styles.xml"] = STYLES
    order = [
        "[Content_Types].xml",
        "_rels/.rels",
        "xl/workbook.xml",
        "xl/_rels/workbook.xml.rels",
        "xl/styles.xml",
        *(f"xl/worksheets/sheet{k}.xml" for k in range(1, len(sheets) + 1)),
    ]
    tmp = path.with_name(path.name + ".part")
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in order:
            info = zipfile.ZipInfo(name, date_time=_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, parts[name])
    tmp.replace(path)
    return counts


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref)
    if not letters:
        raise WorkbookError(f"unexpected cell reference {ref!r}")
    n = 0
    for ch in letters.group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def sheet_names(path: Path | str) -> list[str]:
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("xl/workbook.xml"))
    return [s.get("name", "") for s in root.iter(f"{{{MAIN}}}sheet")]


def read_sheet(path: Path | str, name: str) -> list[list[str]]:
    """The rows of one sheet as text (an empty cell is ``""``), as this module wrote them."""
    names = sheet_names(path)
    if name not in names:
        raise WorkbookError(f"{path}: no sheet named {name!r}")
    part = f"xl/worksheets/sheet{names.index(name) + 1}.xml"
    rows: list[list[str]] = []
    with zipfile.ZipFile(path) as zf, zf.open(part) as fh:
        for _, elem in ET.iterparse(fh, events=("end",)):
            if elem.tag != f"{{{MAIN}}}row":
                continue
            row: list[str] = []
            for c in elem.iter(f"{{{MAIN}}}c"):
                i = _col_index(c.get("r", ""))
                row.extend([""] * (i - len(row)))
                if c.get("t") == "inlineStr":
                    row.append("".join(t.text or "" for t in c.iter(f"{{{MAIN}}}t")))
                else:
                    v = c.find(f"{{{MAIN}}}v")
                    row.append("" if v is None or v.text is None else v.text)
            rows.append(row)
            elem.clear()
    return rows
