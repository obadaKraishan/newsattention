"""The recheck: how often two passes of the same reader over the same events agree.

A blind copy of 30 sampled events, in a new order and with new numbers, was answered again by
the reader of the three review sheets (:func:`newsattention.review.draw_recheck`). This module
matches each recheck event with its first answer by event id, through the two keys (the sample
design, which places each event on a first sheet, and the recheck key, which places it on the
copy), and measures, for each question:

- **agreement:** the same page both times, or "none" both times; the share of events, with a
  Wilson 95% interval;
- **Krippendorff's alpha** (nominal): the categories are the event's pages (a link of that
  event, ``<event id>#<link>``) and "none"; with a bootstrap 95% interval over events;
- the same two figures for the coarser answer, "a page" against "none".

The recheck measures consistency, not a share of the frame, so the figures are unweighted; the
sample-weighted agreement is given beside them, labelled as such. Nothing here reads an event's
text, a title or a note's words: only the answer cells and whether a note exists
(:func:`newsattention.review.read_answers`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from newsattention import reliability

NONE = "none"
QUESTIONS = ("Q1", "Q2")
SEED = 20261130
REPS = 10_000


@dataclass(frozen=True)
class Pair:
    """One event answered twice."""

    event_id: str
    stratum: str
    weight: float
    first: Mapping[str, Any]  # Q1, Q2, note
    second: Mapping[str, Any]


def match(
    design: Sequence[Mapping[str, Any]],
    key: Mapping[str, Any],
    first: Sequence[Mapping[str, Any]],
    second: Sequence[Mapping[str, Any]],
) -> list[Pair]:
    """One :class:`Pair` per recheck event, matched by event id through both keys.

    ``first`` holds the first pass's answers (each with its ``sheet`` file name), ``second``
    the recheck copy's. Every place an event is named must agree: the recheck number in the
    key and on the copy, the first sheet and number in the key and in the design, and the
    number of links on both sheets and in the key; otherwise nothing is scored.
    """
    by_design = {d["event_id"]: d for d in design}
    by_first = {a["event_id"]: a for a in first}
    by_second = {a["event_id"]: a for a in second}
    events = list(key["events"])
    if len(by_second) != len(events) or len(second) != len(events):
        raise ValueError(
            f"the recheck copy holds {len(second)} events, its key {len(events)}: "
            "was another copy given?"
        )
    out = []
    for k in events:
        eid, where = k["event_id"], f"recheck event {k['number']}"
        d, a, b = by_design.get(eid), by_first.get(eid), by_second.get(eid)
        if b is None:
            raise ValueError(f"{where}: the recheck copy does not hold this event")
        if int(b["number"]) != int(k["number"]):
            raise ValueError(f"{where}: the copy has it as event {b['number']}")
        if d is None:
            raise ValueError(f"{where}: the sample design has no entry for this event")
        if (d["sheet"], int(d["number"])) != (k["first_sheet"], int(k["first_number"])):
            raise ValueError(
                f"{where}: the key places it on {k['first_sheet']} event {k['first_number']}, "
                f"the design on {d['sheet']} event {d['number']}"
            )
        if d.get("stratum") != k.get("stratum"):
            raise ValueError(f"{where}: the key and the design give different strata")
        if a is None:
            raise ValueError(f"{where}: no first sheet holds this event")
        if (a["sheet"], int(a["number"])) != (d["sheet"], int(d["number"])):
            raise ValueError(
                f"{where}: the first sheets have it as {a['sheet']} event {a['number']}, the "
                f"design as {d['sheet']} event {d['number']}"
            )
        if not int(a["links"]) == int(b["links"]) == int(k["links"]):
            raise ValueError(
                f"{where}: {a['links']} links on the first sheet, {b['links']} on the copy, "
                f"{k['links']} in the key"
            )
        out.append(
            Pair(
                event_id=eid,
                stratum=d["stratum"],
                weight=float(d["weight"]),
                first={q: a[q] for q in (*QUESTIONS, "note")},
                second={q: b[q] for q in (*QUESTIONS, "note")},
            )
        )
    return out


def fine(pair: Pair, q: str, which: str) -> str:
    """The answer as a category: ``none``, or the page as ``<event id>#<link>``."""
    value = getattr(pair, which)[q]
    return NONE if value == NONE else f"{pair.event_id}#{value}"


def coarse(pair: Pair, q: str, which: str) -> str:
    """The answer as "a page" or "none"."""
    return NONE if getattr(pair, which)[q] == NONE else "page"


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def agreement_block(
    pairs: Sequence[Pair], q: str, level_of: Any, reps: int = REPS, seed: int = SEED
) -> dict[str, Any]:
    """Agreement (Wilson 95%), Krippendorff's alpha (bootstrap 95%) and the sample-weighted
    agreement, for one question at one level (``fine`` or ``coarse``)."""
    units = [(level_of(p, q, "first"), level_of(p, q, "second")) for p in pairs]
    agree = [a == b for a, b in units]
    k, n = sum(agree), len(agree)
    wil = reliability.wilson(k, n)
    total_w = sum(p.weight for p in pairs)
    boot = reliability.bootstrap_alpha(units, reps, seed)
    return {
        "events": n,
        "agree_events": k,
        "agreement": _r(k / n) if n else None,
        "agreement_wilson95": None if wil is None else [_r(wil[0]), _r(wil[1])],
        "alpha": _r(reliability.alpha_nominal(units)),
        "alpha_bootstrap95": None
        if boot["interval"] is None
        else [_r(boot["interval"][0]), _r(boot["interval"][1])],
        "alpha_undefined_resamples": boot["undefined_resamples"],
        "sample_weighted_agreement": _r(
            sum(p.weight for p, ok in zip(pairs, agree, strict=True) if ok) / total_w
        )
        if total_w
        else None,
    }


def answer_counts(pairs: Sequence[Pair], q: str) -> dict[str, Any]:
    """How the answers moved between the passes (counts of events only)."""
    both_none = sum(1 for p in pairs if p.first[q] == NONE and p.second[q] == NONE)
    same_page = sum(1 for p in pairs if p.first[q] != NONE and p.first[q] == p.second[q])
    other_page = sum(
        1 for p in pairs if NONE not in (p.first[q], p.second[q]) and p.first[q] != p.second[q]
    )
    page_then_none = sum(1 for p in pairs if p.first[q] != NONE and p.second[q] == NONE)
    none_then_page = sum(1 for p in pairs if p.first[q] == NONE and p.second[q] != NONE)
    return {
        "page_first_pass": sum(1 for p in pairs if p.first[q] != NONE),
        "page_second_pass": sum(1 for p in pairs if p.second[q] != NONE),
        "both_none": both_none,
        "same_page": same_page,
        "different_pages": other_page,
        "page_then_none": page_then_none,
        "none_then_page": none_then_page,
    }


def _when(text: str | None) -> datetime | None:
    if not text:
        return None
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def gap_days(first_saved: Sequence[str | None], second_saved: str | None) -> float | None:
    """Days from the last save of the first sheets to the save of the recheck copy."""
    firsts = [t for t in (_when(s) for s in first_saved) if t is not None]
    second = _when(second_saved)
    if not firsts or second is None or len(firsts) != len(first_saved):
        return None
    return round((second - max(firsts)).total_seconds() / 86400, 2)


def summarize(pairs: Sequence[Pair], reps: int = REPS, seed: int = SEED) -> dict[str, Any]:
    """Every aggregate of the recheck; no event is named."""
    out: dict[str, Any] = {
        "events": len(pairs),
        "strata": {
            s: sum(1 for p in pairs if p.stratum == s) for s in sorted({p.stratum for p in pairs})
        },
        "bootstrap": {"reps": reps, "seed": seed, "level": reliability.LEVEL},
        "categories": "Q fine: the event's pages (a link of that event) and none; "
        "Q coarse: a page or none",
    }
    for q in QUESTIONS:
        out[q] = {
            "fine": agreement_block(pairs, q, fine, reps, seed),
            "coarse": agreement_block(pairs, q, coarse, reps, seed),
            "answers": answer_counts(pairs, q),
        }
    out["notes"] = {
        "first_pass": sum(1 for p in pairs if p.first["note"]),
        "second_pass": sum(1 for p in pairs if p.second["note"]),
        "both": sum(1 for p in pairs if p.first["note"] and p.second["note"]),
    }
    return out
