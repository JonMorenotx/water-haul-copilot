"""Haul tickets and SWD receipts: CSV input/output and an offline parser for messy driver notes.

tickets.csv   ticket,date,lease,tank,bbl,swd,truck,note
swd.csv       ticket,date,swd,bbl[,note]   (one row per load received at the disposal well)
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, fields
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

TICKET_COLUMNS = ["ticket", "date", "lease", "tank", "bbl", "swd", "truck", "note"]
RECEIPT_COLUMNS = ["ticket", "date", "swd", "bbl", "note"]


@dataclass
class Ticket:
    ticket: str = ""
    date: str = ""
    lease: str = ""
    tank: str = ""
    bbl: str = ""
    swd: str = ""
    truck: str = ""
    note: str = ""

    @property
    def volume(self) -> Optional[float]:
        try:
            return float(self.bbl)
        except ValueError:
            return None


@dataclass
class Receipt:
    ticket: str = ""
    date: str = ""
    swd: str = ""
    bbl: str = ""
    note: str = ""

    @property
    def volume(self) -> Optional[float]:
        try:
            return float(self.bbl)
        except ValueError:
            return None


def _read(path: str, cls, required: Sequence[str]):
    with open(path, newline="") as fh:
        lines = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    rd = csv.DictReader(lines)
    cols = {(c or "").strip() for c in (rd.fieldnames or [])}
    missing = [c for c in required if c not in cols]
    if missing:
        raise ValueError(f"{path}: missing column(s) {', '.join(missing)}")
    names = {f.name for f in fields(cls)}
    return [cls(**{k.strip(): (v or "").strip() for k, v in r.items() if k and k.strip() in names}) for r in rd]


def read_tickets(path: str) -> List[Ticket]:
    return _read(path, Ticket, ["ticket", "date", "lease", "bbl"])


def read_receipts(path: str) -> List[Receipt]:
    return _read(path, Receipt, ["ticket", "swd", "bbl"])


def write_tickets(tickets: Iterable[Ticket], path: Optional[str], handle=None) -> None:
    def _w(fh):
        w = csv.DictWriter(fh, fieldnames=TICKET_COLUMNS, lineterminator="\n")
        w.writeheader()
        for t in tickets:
            w.writerow({c: getattr(t, c) for c in TICKET_COLUMNS})

    if handle is not None:
        _w(handle)
    else:
        with open(path, "w", newline="") as fh:
            _w(fh)


# ---- offline parser for messy driver notes -------------------------------------------------

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

_DATE_NAME = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", re.I)
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DATE_SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")
_TICKET = re.compile(r"(?:\b(?:ticket|tkt|tix)\b\s*(?:no\.?|number)?\s*#?\s*|#\s*)([A-Za-z]{0,3}-?\d{3,9})\b", re.I)
_BBL = re.compile(r"(\d{1,4}(?:\.\d+)?)\s*(?:bbls?|barrels?)\b", re.I)
_TANK = re.compile(r"\b(WT\s?-?\d*|water\s+tank\s*#?\s*\d*|tank\s*#?\s*\d+)\b", re.I)
_TRUCK = re.compile(r"\btruck\s*#?\s*([A-Za-z0-9-]+)", re.I)
_LEASE_GENERIC = re.compile(r"\b((?:[A-Za-z]+\s+){0,2}lease\s+[A-Za-z0-9]+)\b", re.I)
_SWD_GENERIC = re.compile(r"\b((?:[A-Za-z]+\s+){0,2}swd\s+[A-Za-z0-9]+)\b", re.I)


def _norm_tank(text: str) -> str:
    t = re.sub(r"[\s#-]+", "", text).upper()
    if t.startswith("WATERTANK"):
        t = "WT" + t[len("WATERTANK"):]
    elif t.startswith("TANK"):
        t = "WT" + t[len("TANK"):]
    return t


def _find_name(line: str, known: Sequence[str], generic) -> str:
    low = line.lower()
    for name in sorted(known, key=len, reverse=True):
        if name.lower() in low:
            return name
    m = generic.search(line)
    return m.group(1).strip() if m else ""


def parse_notes(text: str, known_leases: Sequence[str] = (), known_swds: Sequence[str] = (),
                default_year: int = 0, default_lease: str = "", default_date: str = "") -> List[Ticket]:
    """Parse driver notes, one load per line. Lines that don't look like a load are kept as
    tickets with only a note, so nothing is silently dropped."""
    year = default_year or date.today().year
    out: List[Ticket] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        t = Ticket()
        d = _DATE_ISO.search(line)
        if d:
            t.date = d.group(0)
        else:
            m = _DATE_NAME.search(line)
            s = _DATE_SLASH.search(line)
            try:
                if m:
                    t.date = date(year, MONTHS[m.group(1).lower()], int(m.group(2))).isoformat()
                elif s:
                    y = int(s.group(3)) if s.group(3) else year
                    y += 2000 if y < 100 else 0
                    t.date = date(y, int(s.group(1)), int(s.group(2))).isoformat()
            except ValueError:
                t.date = ""
        t.date = t.date or default_date
        nums = _TICKET.findall(line)
        t.ticket = nums[0] if nums else ""
        if len(nums) > 1:
            t.note = f"line mentions {len(nums)} tickets ({', '.join(nums)}); split into one row per load"
        m = _BBL.search(line)
        t.bbl = m.group(1) if m else ""
        m = _TANK.search(line)
        t.tank = _norm_tank(m.group(1)) if m else ""
        m = _TRUCK.search(line)
        t.truck = m.group(1) if m else ""
        t.lease = _find_name(line, known_leases, _LEASE_GENERIC) or default_lease
        t.swd = _find_name(line, known_swds, _SWD_GENERIC)
        if not (t.ticket or t.bbl):
            t.note = f"could not parse: {line}"
        out.append(t)
    return out
