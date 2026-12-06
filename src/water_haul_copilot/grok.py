"""xAI Grok API engine.

Uses the Responses API (https://api.x.ai/v1/responses). Ticket parsing uses a JSON schema so Grok
returns tickets that always match the expected structure.

The API key is read from the XAI_API_KEY environment variable. It is never printed, logged, or
written to any output file.
"""

from __future__ import annotations

import json
import os
from typing import List, Optional, Sequence

import requests

from .tickets import Ticket

API_URL = os.environ.get("XAI_BASE_URL", "https://api.x.ai/v1").rstrip("/") + "/responses"
DEFAULT_MODEL = os.environ.get("WATER_HAUL_COPILOT_MODEL", "grok-4.3")
TIMEOUT = 120


class GrokError(RuntimeError):
    pass


def have_key() -> bool:
    return bool(os.environ.get("XAI_API_KEY"))


def _nullable(t: str) -> dict:
    return {"type": [t, "null"]}


TICKET_SCHEMA = {
    "type": "object",
    "properties": {
        "tickets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ticket": _nullable("string"),
                    "date": _nullable("string"),
                    "lease": _nullable("string"),
                    "tank": _nullable("string"),
                    "barrels": _nullable("number"),
                    "swd": _nullable("string"),
                    "truck": _nullable("string"),
                    "note": {"type": "string"},
                },
                "required": ["ticket", "date", "lease", "tank", "barrels", "swd", "truck", "note"],
            },
        }
    },
    "required": ["tickets"],
}

PARSE_INSTRUCTIONS = """You convert a water hauler's or driver's messy notes into structured haul tickets.
Each ticket is one truck load of produced water picked up from a lease tank and taken to a disposal well (SWD).
Rules:
- Only record what the notes say. Never invent ticket numbers, volumes, dates, leases, tanks or disposal wells.
  Use null for anything the notes don't give.
- One ticket per load. Keep ticket numbers exactly as written.
- Volumes are barrels (bbl). "130 bbl", "130 barrels", "130b" all mean 130.
- Water tanks are named WT, WT1, WT2 ... Normalize "water tank 2" or "tank 2" to WT2.
- Dates: use YYYY-MM-DD. If a date has no year use {year}. If the notes give no date use null.
- If the notes give no lease name use "{lease}" (null if that is "unknown").
- Put anything useful that doesn't fit a field (a problem, a delay, a doubt) in note, in the writer's words.
- A line that is not a load (chatter, a reminder) becomes a ticket with only a note.
{leases}{swds}"""


def _post(payload: dict) -> dict:
    key = os.environ.get("XAI_API_KEY")
    if not key:
        raise GrokError("XAI_API_KEY is not set")
    try:
        resp = requests.post(API_URL, json=payload, timeout=TIMEOUT,
                             headers={"Authorization": f"Bearer {key}",
                                      "Content-Type": "application/json"})
    except requests.RequestException as exc:  # message never contains the key
        raise GrokError(f"request to xAI failed: {type(exc).__name__}") from None
    if resp.status_code != 200:
        detail = resp.text[:300].replace(key, "***")
        raise GrokError(f"xAI API returned HTTP {resp.status_code}: {detail}")
    return resp.json()


def _output_text(data: dict) -> str:
    if isinstance(data.get("output_text"), str):
        return data["output_text"]
    for item in data.get("output", []):
        if item.get("type") == "message":
            for c in item.get("content", []):
                if c.get("type") == "output_text":
                    return c.get("text", "")
    raise GrokError("xAI response had no output text")


def _fmt_bbl(x) -> str:
    if x is None:
        return ""
    x = float(x)
    return str(int(x)) if x.is_integer() else f"{x:g}"


def tickets_from_json(items: list) -> List[Ticket]:
    out = []
    for t in items:
        out.append(Ticket(ticket=str(t.get("ticket") or ""), date=t.get("date") or "", lease=t.get("lease") or "",
                          tank=(t.get("tank") or "").upper(), bbl=_fmt_bbl(t.get("barrels")),
                          swd=t.get("swd") or "", truck=str(t.get("truck") or ""), note=t.get("note") or ""))
    return out


def parse_with_grok(notes: str, lease: str = "", year: int = 0, known_leases: Sequence[str] = (),
                    known_swds: Sequence[str] = (), model: Optional[str] = None) -> List[Ticket]:
    instructions = PARSE_INSTRUCTIONS.format(
        year=year, lease=lease or "unknown",
        leases=("- Known lease names (use these spellings): " + "; ".join(known_leases) + "\n") if known_leases else "",
        swds=("- Known disposal wells (use these spellings): " + "; ".join(known_swds) + "\n") if known_swds else "")
    payload = {
        "model": model or DEFAULT_MODEL,
        "input": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": notes},
        ],
        "text": {"format": {"type": "json_schema", "name": "haul_tickets",
                            "schema": TICKET_SCHEMA, "strict": True}},
        "store": False,
    }
    text = _output_text(_post(payload))
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise GrokError("xAI response was not valid JSON") from None
    return tickets_from_json(data.get("tickets", []))


DISPATCH_INSTRUCTIONS = """You write a short plain-English dispatch note for a produced-water hauling dispatcher
about a DRAFT load list. Use ONLY the rows given. Do not add numbers, causes, trucks, drivers, companies or
facts that are not in the data. Lead with the priority 1 loads that are due first, then say which loads share a
lease or route so trips can be combined. Mention any note in the data that needs a human check. Do not say that
anything has been sent or scheduled; it is a draft. Under 180 words. Plain text with short bullet points, no tables."""

SUMMARY_INSTRUCTIONS = """You write a short plain-English note for an operator's office about a haul ticket vs
disposal (SWD) receipt reconciliation. Use ONLY the exceptions given. Do not add numbers, causes or facts that are
not in the data; where a cause is unknown, say what to check (for example "ask the hauler for the paper ticket").
Group by priority, highest first. Under 200 words. Plain text with short bullet points, no tables."""


def _write(instructions: str, data: str, model: Optional[str]) -> str:
    payload = {
        "model": model or DEFAULT_MODEL,
        "input": [{"role": "system", "content": instructions}, {"role": "user", "content": data}],
        "store": False,
    }
    return _output_text(_post(payload)).strip()


def dispatch_note_with_grok(loads_csv: str, model: Optional[str] = None) -> str:
    return _write(DISPATCH_INSTRUCTIONS, loads_csv, model)


def summarize_with_grok(exceptions_csv: str, model: Optional[str] = None) -> str:
    return _write(SUMMARY_INSTRUCTIONS, exceptions_csv, model)
