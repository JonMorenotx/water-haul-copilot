"""Reconcile haul tickets with SWD (saltwater disposal) receipts, and optionally with tank gauge drops.

Checks (severity in brackets):
  missing_receipt     ticket has no SWD receipt                                   [high]
  orphan_receipt      SWD receipt has no matching ticket                           [medium]
  volume_mismatch     ticket and receipt volumes differ by more than tolerance     [high if receipt short, else medium]
  duplicate_ticket    the same ticket number appears more than once                [high]
  possible_duplicate  different ticket numbers, same lease/tank/date/volume        [medium]
  duplicate_receipt   the same ticket was received/billed twice                    [high]
  over_capacity       volume is more than the truck can legally/physically carry   [high]
  swd_mismatch        ticket names a different disposal well than the receipt      [medium]
  incomplete_ticket   ticket is missing a number, volume, date or lease            [medium]
  drop_mismatch       ticket volume does not match the tank's gauge drop           [medium]
  ticket_no_drop      ticket but the tank level did not fall                       [medium]
  drop_no_ticket      the tank level fell like a haul but there is no ticket       [medium]
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .forecast import fill_rate
from .model import Reading, Tank, group_readings, key
from .tickets import Receipt, Ticket

SEV_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class Tolerances:
    truck_bbl: float = 130.0
    truck_tol_pct: float = 5.0     # allow this much over the truck size before flagging
    vol_tol_bbl: float = 3.0       # ticket vs receipt: allowed difference is the larger of bbl and %
    vol_tol_pct: float = 3.0
    drop_tol_bbl: float = 10.0     # ticket vs tank drop: allowed difference is the larger of bbl and %
    drop_tol_pct: float = 10.0
    min_drop_bbl: float = 15.0     # a gauge fall smaller than this is not treated as a haul


@dataclass
class Exc:
    severity: str
    check: str
    ticket: str
    date: str
    lease: str
    tank: str
    detail: str


@dataclass
class MatchResult:
    exceptions: List[Exc] = field(default_factory=list)
    n_tickets: int = 0
    n_receipts: int = 0
    n_matched: int = 0
    ticket_bbl: float = 0.0
    receipt_bbl: float = 0.0
    drop_checked: int = 0
    drop_skipped: int = 0


def _tk(s: str) -> str:
    return s.strip().upper().lstrip("#")


def _fmt(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".")


def match(tickets: List[Ticket], receipts: List[Receipt], tol: Tolerances,
          readings: Optional[List[Reading]] = None,
          tanks: Optional[Dict[Tuple[str, str], Tank]] = None) -> MatchResult:
    res = MatchResult(n_tickets=len(tickets), n_receipts=len(receipts))
    ex = res.exceptions

    def add(sev, check, t: Optional[Ticket], detail, ticket="", dt="", lease="", tank=""):
        ex.append(Exc(sev, check, ticket or (t.ticket if t else ""), dt or (t.date if t else ""),
                      lease or (t.lease if t else ""), tank or (t.tank if t else ""), detail))

    # --- incomplete tickets --------------------------------------------------------------
    usable: List[Ticket] = []
    for t in tickets:
        missing = [n for n, v in (("ticket number", t.ticket), ("volume", t.volume is not None and t.bbl),
                                  ("date", t.date), ("lease", t.lease)) if not v]
        if missing:
            add("medium", "incomplete_ticket", t, "missing " + ", ".join(missing) + (f" ({t.note})" if t.note else ""))
        if t.ticket and t.volume is not None:
            usable.append(t)

    # --- duplicate tickets ---------------------------------------------------------------
    seen: Dict[str, Ticket] = {}
    firsts: List[Ticket] = []
    for t in usable:
        k = _tk(t.ticket)
        if k in seen:
            first = seen[k]
            same = abs((first.volume or 0) - (t.volume or 0)) < 0.05
            add("high", "duplicate_ticket", t,
                f"ticket listed more than once ({'same' if same else 'different'} volume: "
                f"{_fmt(first.volume)} and {_fmt(t.volume)} bbl); don't pay twice")
        else:
            seen[k] = t
            firsts.append(t)
    combos: Dict[tuple, Ticket] = {}
    for t in firsts:
        c = (t.lease.lower(), t.tank.upper(), t.date, round(t.volume or 0, 1))
        if t.tank and c in combos:
            add("medium", "possible_duplicate", t,
                f"same lease, tank, date and volume as ticket {combos[c].ticket}; check it isn't a re-keyed duplicate")
        else:
            combos[c] = t

    # --- receipts ------------------------------------------------------------------------
    rec_by: Dict[str, Receipt] = {}
    for r in receipts:
        k = _tk(r.ticket)
        if not k or r.volume is None:
            add("medium", "incomplete_receipt", None, f"SWD receipt missing ticket number or volume ({r.swd or '?'})",
                ticket=r.ticket, dt=r.date)
            continue
        if k in rec_by:
            add("high", "duplicate_receipt", None,
                f"SWD receipt for this ticket appears twice ({rec_by[k].swd}, {_fmt(rec_by[k].volume)} and "
                f"{_fmt(r.volume)} bbl); disposal may be billed twice", ticket=r.ticket, dt=r.date)
        else:
            rec_by[k] = r

    matched_keys = set()
    all_nums = {_tk(t.ticket) for t in tickets if t.ticket}
    for t in firsts:
        k = _tk(t.ticket)
        res.ticket_bbl += t.volume or 0
        if t.volume > tol.truck_bbl * (1 + tol.truck_tol_pct / 100):
            add("high", "over_capacity", t, f"ticket says {_fmt(t.volume)} bbl, more than a {tol.truck_bbl:g} bbl truck "
                f"holds; check the ticket or the truck size")
        r = rec_by.get(k)
        if r is None:
            add("high", "missing_receipt", t, f"no SWD receipt for {_fmt(t.volume)} bbl"
                + (f" sent to {t.swd}" if t.swd else ""))
            continue
        matched_keys.add(k)
        res.n_matched += 1
        res.receipt_bbl += r.volume
        allowed = max(tol.vol_tol_bbl, tol.vol_tol_pct / 100 * t.volume)
        diff = r.volume - t.volume
        if abs(diff) > allowed:
            add("high" if diff < 0 else "medium", "volume_mismatch", t,
                f"ticket {_fmt(t.volume)} bbl vs SWD receipt {_fmt(r.volume)} bbl at {r.swd or '?'} "
                f"({diff:+.1f} bbl, allowed {allowed:.1f})")
        if r.volume > tol.truck_bbl * (1 + tol.truck_tol_pct / 100) and t.volume <= tol.truck_bbl * (1 + tol.truck_tol_pct / 100):
            add("high", "over_capacity", t, f"SWD receipt shows {_fmt(r.volume)} bbl, more than a "
                f"{tol.truck_bbl:g} bbl truck holds")
        if t.swd and r.swd and t.swd.strip().lower() != r.swd.strip().lower():
            add("medium", "swd_mismatch", t, f"ticket says {t.swd}; receipt is from {r.swd}")
    for k, r in rec_by.items():
        if k not in matched_keys and k not in all_nums:
            add("medium", "orphan_receipt", None, f"SWD receipt ({r.swd or '?'}, {_fmt(r.volume)} bbl) has no matching "
                "haul ticket", ticket=r.ticket, dt=r.date)

    if readings and tanks:
        _check_drops(firsts, readings, tanks, tol, res)

    ex.sort(key=lambda e: (SEV_ORDER[e.severity], e.date, e.ticket, e.check))
    return res


def _check_drops(tickets: List[Ticket], readings: List[Reading], tanks, tol: Tolerances, res: MatchResult) -> None:
    groups = group_readings(readings)
    # drop events per tank: [end_time, bbl hauled, used]. The tank kept filling while the truck was
    # there, so the bbl hauled is the gauge fall plus the estimated production over the interval.
    events: Dict[Tuple[str, str], List[list]] = {}
    for k, rs in groups.items():
        rate = fill_rate(rs, 3650)[0] or 0.0
        for a, b in zip(rs, rs[1:]):
            if a.level_bbl - b.level_bbl >= tol.min_drop_bbl:
                days = (b.when - a.when).total_seconds() / 86400
                events.setdefault(k, []).append([b.when, a.level_bbl - b.level_bbl + rate * days, False])
    # group tickets by tank + day
    by_tank_day: Dict[Tuple[str, str, str], List[Ticket]] = {}
    for t in tickets:
        k = key(t.lease, t.tank) if t.tank else None
        if k is None:
            cands = [kk for kk in groups if kk[0] == t.lease.strip().lower()]
            k = cands[0] if len(cands) == 1 else None
        if k is None or k not in groups or not t.date:
            res.drop_skipped += 1
            continue
        by_tank_day.setdefault((k[0], k[1], t.date), []).append(t)
    dates = [t.date for t in tickets if t.date]
    lo = min(dates) if dates else ""
    hi = max(dates) if dates else ""
    for (lease_k, tank_k, day), ts in sorted(by_tank_day.items(), key=lambda kv: kv[0][2]):
        k = (lease_k, tank_k)
        rs = groups[k]
        day_start = datetime.strptime(day, "%Y-%m-%d")
        if rs[0].when > day_start + timedelta(days=1) or rs[-1].when < day_start:
            res.drop_skipped += len(ts)  # no gauges around that day, can't check
            continue
        total = sum(t.volume or 0 for t in ts)
        ev = None
        for e in events.get(k, []):
            if not e[2] and day_start <= e[0] < day_start + timedelta(days=2) and e[0].date() >= day_start.date():
                ev = e
                break
        tank_name = tanks[k].tank
        lease_name = tanks[k].lease
        ids = "/".join(t.ticket for t in ts)
        res.drop_checked += len(ts)
        if ev is None:
            add_exc(res, "medium", "ticket_no_drop", ids, day, lease_name, tank_name,
                    f"ticket(s) total {_fmt(total)} bbl but no matching fall in the {tank_name} gauges around that date")
            continue
        ev[2] = True
        allowed = max(tol.drop_tol_bbl, tol.drop_tol_pct / 100 * total)
        if abs(ev[1] - total) > allowed:
            add_exc(res, "medium", "drop_mismatch", ids, day, lease_name, tank_name,
                    f"ticket(s) total {_fmt(total)} bbl but {tank_name} fell {_fmt(ev[1])} bbl "
                    f"(allowed {allowed:.1f}); fall plus estimated production")
    for k, evs in events.items():
        for when, drop, used in evs:
            d = when.strftime("%Y-%m-%d")
            if not used and lo and (lo <= d <= hi or lo <= (when - timedelta(days=1)).strftime("%Y-%m-%d") <= hi):
                add_exc(res, "medium", "drop_no_ticket", "", d, tanks[k].lease, tanks[k].tank,
                        f"{tanks[k].tank} fell {_fmt(drop)} bbl with no haul ticket logged")


def add_exc(res: MatchResult, sev, check, ticket, dt, lease, tank, detail):
    res.exceptions.append(Exc(sev, check, ticket, dt, lease, tank, detail))


EXC_COLUMNS = ["severity", "check", "ticket", "date", "lease", "tank", "detail"]


def exceptions_csv(res: MatchResult) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(EXC_COLUMNS)
    for e in res.exceptions:
        w.writerow([e.severity, e.check, e.ticket, e.date, e.lease, e.tank, e.detail])
    return buf.getvalue()


def markdown_report(res: MatchResult, title: str = "Haul ticket vs SWD receipt reconciliation",
                    summary: Optional[str] = None) -> str:
    sev = {s: sum(e.severity == s for e in res.exceptions) for s in SEV_ORDER}
    out = [f"# {title}", "",
           f"{res.n_tickets} tickets ({res.ticket_bbl:.0f} bbl hauled), {res.n_receipts} SWD receipts, "
           f"{res.n_matched} matched ({res.receipt_bbl:.0f} bbl received)."]
    if res.drop_checked or res.drop_skipped:
        out.append(f"Tank-drop check: {res.drop_checked} ticket(s) compared with gauges, "
                   f"{res.drop_skipped} skipped (no tank or no gauges around the date).")
    out += ["", f"**{len(res.exceptions)} exceptions**: {sev['high']} high, {sev['medium']} medium, {sev['low']} low.", ""]
    if summary:
        out += ["## Summary (AI-generated)", "",
                "> Written by Grok from the exceptions table below. Check it against the table.", "",
                summary.strip(), ""]
    if res.exceptions:
        out += ["## Exceptions", "", "| Severity | Date | Ticket | Lease | Tank | Check | Detail |",
                "|---|---|---|---|---|---|---|"]
        for e in res.exceptions:
            out.append(f"| {e.severity} | {e.date or '-'} | {e.ticket or '-'} | {e.lease or '-'} | {e.tank or '-'} | "
                       f"{e.check} | {e.detail.replace('|', '/')} |")
        out.append("")
    out += ["---", "A flag means \"look at this\", not \"someone did something wrong\". Confirm against the paper tickets "
            "and the disposal well's records before disputing a bill.", ""]
    return "\n".join(out)
