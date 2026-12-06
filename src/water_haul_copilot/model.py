"""Tank configuration and gauge history input.

Two gauge history formats are accepted (detected from the header):

* pumper-copilot gauge sheet: ``date,lease,record,tank,well,kind,feet,inches,...``.
  Only ``record=tank`` rows with ``kind=water`` are used. Feet and inches are converted to
  barrels with the tank's ``capacity_bbl`` / ``height_ft`` from tanks.csv.
* generic CSV: ``date,lease,tank`` plus ``level_bbl`` or ``level_in`` (total inches).

``date`` is ``YYYY-MM-DD`` or ``YYYY-MM-DD HH:MM``. A date with no time is assumed to be a
morning gauge (``--gauge-time``, default 07:00).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DT_FMT = "%Y-%m-%d %H:%M"


@dataclass
class Tank:
    lease: str
    tank: str
    capacity_bbl: float
    height_in: float
    route: str = ""
    haul_pct: Optional[float] = None  # per-tank override of the haul level, percent of capacity

    @property
    def bbl_per_inch(self) -> float:
        return self.capacity_bbl / self.height_in


@dataclass
class Reading:
    lease: str
    tank: str
    when: datetime
    level_bbl: float


def key(lease: str, tank: str) -> Tuple[str, str]:
    return (lease.strip().lower(), tank.strip().upper())


def parse_when(text: str, default_time: time = time(7, 0)) -> datetime:
    text = text.strip().replace("T", " ")
    for fmt in (DT_FMT, "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    try:
        d = datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"unrecognized date/time {text!r}; use YYYY-MM-DD or YYYY-MM-DD HH:MM") from None
    return datetime.combine(d.date(), default_time)


def parse_clock(text: str) -> time:
    try:
        h, m = text.split(":")
        return time(int(h), int(m))
    except ValueError:
        raise ValueError(f"bad time {text!r}; use HH:MM") from None


def _num(text: str, what: str, where: str) -> float:
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"{where}: {what} {text!r} is not a number") from None


def _rows(path: str):
    with open(path, newline="") as fh:
        lines = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def load_tanks(path: str) -> Dict[Tuple[str, str], Tank]:
    """tanks.csv: lease,tank,capacity_bbl,height_ft[,route][,haul_pct]."""
    tanks: Dict[Tuple[str, str], Tank] = {}
    for n, r in enumerate(_rows(path), start=2):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        where = f"{path} line {n}"
        for col in ("lease", "tank", "capacity_bbl", "height_ft"):
            if not r.get(col):
                raise ValueError(f"{where}: missing {col} (tanks.csv needs lease,tank,capacity_bbl,height_ft)")
        cap = _num(r["capacity_bbl"], "capacity_bbl", where)
        height = _num(r["height_ft"], "height_ft", where) * 12
        if cap <= 0 or height <= 0:
            raise ValueError(f"{where}: capacity_bbl and height_ft must be positive")
        pct = _num(r["haul_pct"], "haul_pct", where) if r.get("haul_pct") else None
        tanks[key(r["lease"], r["tank"])] = Tank(r["lease"], r["tank"], cap, height,
                                                  r.get("route") or r["lease"], pct)
    if not tanks:
        raise ValueError(f"{path}: no tanks found")
    return tanks


def load_readings(path: str, tanks: Dict[Tuple[str, str], Tank],
                  gauge_time: time = time(7, 0)) -> Tuple[List[Reading], List[str]]:
    """Return (readings sorted by tank then time, warnings)."""
    rows = _rows(path)
    if not rows:
        raise ValueError(f"{path}: no rows")
    cols = {(c or "").strip() for c in rows[0].keys()}
    warnings: List[str] = []
    out: List[Reading] = []
    pumper = "record" in cols
    if not pumper and not ({"date", "lease", "tank"} <= cols and ({"level_bbl", "level_in"} & cols)):
        raise ValueError(f"{path}: not a gauge history. Need a pumper-copilot gauge sheet, or a CSV with "
                         "date,lease,tank and level_bbl or level_in")
    for n, r in enumerate(rows, start=2):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        where = f"{path} line {n}"
        if pumper:
            if r.get("record") != "tank" or r.get("kind") != "water" or r.get("feet", "") == "":
                continue
            inches = _num(r["feet"], "feet", where) * 12 + _num(r.get("inches") or "0", "inches", where)
            level = None
        else:
            if not r.get("date") or not r.get("tank"):
                continue
            inches = None
            if r.get("level_bbl"):
                level = _num(r["level_bbl"], "level_bbl", where)
            elif r.get("level_in"):
                inches, level = _num(r["level_in"], "level_in", where), None
            else:
                warnings.append(f"{where}: no level; skipped")
                continue
        t = tanks.get(key(r["lease"], r["tank"]))
        if t is None:
            msg = f"no tank config for {r['lease']} / {r['tank']}; readings skipped"
            if msg not in warnings:
                warnings.append(msg)
            continue
        if level is None:
            level = inches * t.bbl_per_inch
        out.append(Reading(t.lease, t.tank, parse_when(r["date"], gauge_time), level))
    out.sort(key=lambda x: (key(x.lease, x.tank), x.when))
    return out, warnings


def group_readings(readings: List[Reading]) -> Dict[Tuple[str, str], List[Reading]]:
    g: Dict[Tuple[str, str], List[Reading]] = {}
    for r in readings:
        g.setdefault(key(r.lease, r.tank), []).append(r)
    return g


def read_text(path: str) -> str:
    return Path(path).read_text()
