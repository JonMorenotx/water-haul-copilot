"""Draft dispatch sheet: which loads to call in, in what order.

For every tank that is over its haul level, or will reach it inside the horizon, work out how many
truck loads it takes to bring the tank down to the floor level, then rank the loads by urgency and
due time. This is a DRAFT for a dispatcher to review. Nothing here contacts a trucking company.
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from .forecast import TankForecast, _fmt

LOAD_COLUMNS = ["seq", "priority", "due_by", "must_haul_by", "route", "lease", "tank", "load", "of",
                "est_bbl", "tank_now_bbl", "pct_full", "status", "note"]


@dataclass
class Load:
    seq: int
    priority: str
    due_by: datetime
    must_haul_by: Optional[datetime]
    route: str
    lease: str
    tank: str
    load: int
    of: int
    est_bbl: float
    tank_now_bbl: float
    pct_full: float
    status: str
    note: str = ""


def plan_loads(fcs: List[TankForecast], now: datetime, truck_bbl: float = 130.0, floor_pct: float = 10.0,
               horizon_hours: float = 72.0) -> List[Load]:
    if truck_bbl <= 0:
        raise ValueError("truck capacity must be positive")
    horizon = now + timedelta(hours=horizon_hours)
    raw = []
    for f in fcs:
        if f.status == "NO_DATA":
            continue
        if f.status in ("OVERFLOW", "HAUL_NOW"):
            due = now
        elif f.haul_due is None:
            continue
        else:
            due = max(f.haul_due, now)
        if due > horizon:
            continue
        at_due = max(f.haul_level_bbl, f.est_level_bbl)
        floor = f.capacity_bbl * floor_pct / 100
        volume = max(at_due - floor, 0.0)
        n = max(1, int(math.ceil(volume / truck_bbl - 1e-9)))
        hours_to_over = (f.overflow_at - now).total_seconds() / 3600 if f.overflow_at else math.inf
        if f.status in ("OVERFLOW", "HAUL_NOW", "AT_RISK") or hours_to_over <= 24:
            pri = "P1"
        elif due <= now + timedelta(hours=48):
            pri = "P2"
        else:
            pri = "P3"
        remaining = volume
        for i in range(1, n + 1):
            bbl = min(truck_bbl, remaining)
            remaining -= bbl
            raw.append((pri, due, f.overflow_at, f, i, n, bbl))
    raw.sort(key=lambda x: (x[0], x[1], x[2] or datetime.max, x[3].route, x[3].lease, x[3].tank, x[4]))
    loads = []
    for seq, (pri, due, over, f, i, n, bbl) in enumerate(raw, start=1):
        note = f.note
        if f.status == "OVERFLOW":
            note = ("at or above the overflow line now; " + note).strip("; ")
        loads.append(Load(seq, pri, due, over, f.route, f.lease, f.tank, i, n, bbl, f.est_level_bbl,
                          f.pct_full, f.status, note))
    return loads


def loads_csv(loads: List[Load]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=LOAD_COLUMNS, lineterminator="\n")
    w.writeheader()
    for l in loads:
        w.writerow({"seq": l.seq, "priority": l.priority, "due_by": _fmt(l.due_by),
                    "must_haul_by": _fmt(l.must_haul_by), "route": l.route, "lease": l.lease, "tank": l.tank,
                    "load": l.load, "of": l.of, "est_bbl": f"{l.est_bbl:.0f}",
                    "tank_now_bbl": f"{l.tank_now_bbl:.0f}", "pct_full": f"{l.pct_full:.0f}",
                    "status": l.status, "note": l.note})
    return buf.getvalue()


def dispatch_markdown(loads: List[Load], now: datetime, truck_bbl: float, title: str = "Draft water haul dispatch",
                      note: Optional[str] = None) -> str:
    out = [f"# {title}", "",
           f"As of {_fmt(now)}. Truck size assumed: {truck_bbl:g} bbl. "
           "**DRAFT for a dispatcher to review. Nothing has been sent to anyone.**", ""]
    if not loads:
        out += ["No loads needed inside the planning horizon.", ""]
        return "\n".join(out)
    p1 = sum(l.priority == "P1" for l in loads)
    out += [f"**{len(loads)} loads** across {len({l.route for l in loads})} route(s); {p1} are priority 1. "
            "P1 = at/over the haul level, at risk of overflowing before the next pickup, or within 24 h of "
            "the overflow line. P2 = due within 48 h. P3 = later.", ""]
    if note:
        out += ["## Dispatch note (AI-generated)", "",
                "> Written by Grok from the load table below. It is a summary, not a source. "
                "Check it against the table.", "", note.strip(), ""]
    out += ["## Call list in priority order", "",
            "| # | Pri | Due by | Must haul by | Route | Lease | Tank | Load | Est. bbl | Status |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for l in loads:
        out.append(f"| {l.seq} | {l.priority} | {_fmt(l.due_by)} | {_fmt(l.must_haul_by) or '-'} | {l.route} | "
                   f"{l.lease} | {l.tank} | {l.load} of {l.of} | {l.est_bbl:.0f} | {l.status} |")
    out += ["", "## By route (for planning trips)", ""]
    routes: Dict[str, List[Load]] = {}
    for l in loads:
        routes.setdefault(l.route, []).append(l)
    for route, ls in sorted(routes.items(), key=lambda kv: min(x.seq for x in kv[1])):
        out += [f"### {route}", ""]
        leases: Dict[str, List[Load]] = {}
        for l in ls:
            leases.setdefault(l.lease, []).append(l)
        for lease, lls in leases.items():
            total = sum(x.est_bbl for x in lls)
            out.append(f"- **{lease}**: {len(lls)} load(s), about {total:.0f} bbl")
            for l in lls:
                out.append(f"  - #{l.seq} {l.priority} {l.tank} load {l.load} of {l.of}: ~{l.est_bbl:.0f} bbl, "
                           f"due {_fmt(l.due_by)}" + (f" ({l.note})" if l.note else ""))
        out.append("")
    out += ["---", "Estimates come from a straight-line fill rate and each tank's capacity setting. "
            "Verify gauges and volumes before dispatching.", ""]
    return "\n".join(out)
