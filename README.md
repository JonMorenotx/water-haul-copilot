# water-haul-copilot

**Forecast when each produced-water tank will need a truck, draft the haul call list, and catch the billing problems that usually surface weeks later: missing disposal receipts, volume mismatches, duplicate tickets and loads that never left the tank.**

A Python command-line tool for small operators, pumpers, water haulers' dispatchers and lease bookkeepers. It uses the [xAI Grok API](https://docs.x.ai) for plain-English notes and for reading messy driver tickets, and it has an offline fallback, so it still runs with no API key and no signal.

[![tests](https://github.com/JonMorenotx/water-haul-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/JonMorenotx/water-haul-copilot/actions/workflows/ci.yml)
![license](https://img.shields.io/badge/license-MIT-blue)

> All data in this repo is synthetic. "Example Lease A", "Example SWD 1" and every number are made up.

Companion to [pumper-copilot](https://github.com/JonMorenotx/pumper-copilot), which turns pumper notes into the gauge sheets this tool reads, and [run-ticket-copilot](https://github.com/JonMorenotx/run-ticket-copilot), which checks crude oil run tickets against tank gauges and a purchaser statement.

## The problem

On a lot of small leases, produced water is managed by phone. The pumper gauges the water tank, somebody guesses when it will be full, and a hauler gets a call when the tank is already high. Later, the hauler's tickets and the disposal well's receipts show up at the office and nobody has time to compare them line by line. Tanks run over. A load gets billed twice. A ticket says 150 bbl and the tank only dropped 100.

Commercial dispatch and water-logistics software exists for operators who pay for it. I didn't find an open-source tool that goes from gauge history to a call list to ticket-versus-receipt checking. This is that tool, kept small on purpose.

## What it does

| Command | What it does |
|---|---|
| `forecast` | Reads gauge history for water tanks, works out each tank's fill rate (ignoring the intervals where a truck pulled water), and predicts when each tank reaches your haul level and your overflow line. With `--next-pickup`, tanks that would overflow before that pickup are flagged `AT_RISK`. |
| `loads` | Turns the forecast into a prioritized draft call list (CSV and markdown): how many loads each tank needs for your truck size, ranked by urgency and due time, then grouped by route and lease for trip planning. `--grok` adds a plain-English dispatch note, labeled AI-generated. **It is a draft. It never contacts anyone.** |
| `match` | Reconciles haul tickets with saltwater disposal (SWD) receipts and flags missing receipts, receipts nobody ticketed, volume mismatches, duplicate tickets and receipts, loads bigger than the truck, disposal-well mismatches, and (with gauges) tickets that don't match what the tank actually dropped. `--notes` reads messy driver notes with Grok, or a regex parser offline. `--grok-summary` adds a short plain-English note. |

## 5-minute quickstart

```bash
git clone https://github.com/JonMorenotx/water-haul-copilot.git
cd water-haul-copilot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# 1. when does each tank need a truck?
water-haul-copilot forecast examples/gauge_history.csv --tanks examples/tanks.csv --next-pickup "2026-12-08 07:00"

# 2. draft call list (writes dispatch/dispatch.md and dispatch/dispatch.csv)
water-haul-copilot loads examples/gauge_history.csv --tanks examples/tanks.csv --next-pickup "2026-12-08 07:00"

# 3. tickets vs disposal receipts vs tank drops (writes report/report.md and report/exceptions.csv)
water-haul-copilot match examples/tickets.csv examples/swd_receipts.csv \
    --gauges examples/gauge_history.csv --tanks examples/tanks.csv
```

To use Grok, get a key at [console.x.ai](https://console.x.ai) and set it in your shell. Don't put it in a file you commit; `.env` is already in `.gitignore`.

```bash
export XAI_API_KEY=...            # never printed or logged by this tool
water-haul-copilot loads examples/gauge_history.csv --tanks examples/tanks.csv --grok
water-haul-copilot match examples/driver_notes.txt examples/swd_receipts.csv --notes --tanks examples/tanks.csv \
    --year 2026 --save-tickets tickets_parsed.csv --grok-summary
```

The default model is `grok-4.3`. Override it with `--model` or the `WATER_HAUL_COPILOT_MODEL` env var.

It works with [pumper-copilot](https://github.com/JonMorenotx/pumper-copilot) output directly: pass its gauge sheet CSV as the gauge history and the water-tank rows (`kind=water`) are used. See `examples/pumper_gauge_sheet.csv`.

## Example: forecast

`water-haul-copilot forecast examples/gauge_history.csv --tanks examples/tanks.csv --next-pickup "2026-12-08 07:00"`

```text
Forecast as of 2026-12-06 07:00  (haul at 80% full, overflow line 95%)
STATUS    LEASE            TANK  NOW bbl  % FULL  bbl/day  HAUL BY           OVERFLOW AT
OVERFLOW  Example Lease D  WT    290      97%     51.7     2026-12-06 07:00  2026-12-06 07:00
HAUL_NOW  Example Lease C  WT    170      81%     35.8     2026-12-06 07:00  2026-12-07 02:45
AT_RISK   Example Lease A  WT    220      73%     40.0     2026-12-06 19:00  2026-12-07 22:00
SOON      Example Lease B  WT1   275      69%     25.0     2026-12-08 02:12  2026-12-10 11:48
OK        Example Lease B  WT2   134      34%     12.0     2026-12-21 19:00  2026-12-26 19:00
NO_DATA   Example Lease E  WT    160      40%     -        -                 -
```

Example Lease A is only 73% full, but at 40 bbl/day it hits the overflow line on Dec 7 at 22:00, and the next pickup isn't until Dec 8. That is the tank the forecast exists to catch. Example Lease E has one gauge, so there's no fill rate yet and it says so instead of guessing.

## Example: draft dispatch sheet

`loads` on the same data writes `dispatch.md` and `dispatch.csv` (full copies in `examples/sample_output/`). The call list, truck size 130 bbl:

| # | Pri | Due by | Must haul by | Route | Lease | Tank | Load | Est. bbl | Status |
|---|---|---|---|---|---|---|---|---|---|
| 1 | P1 | 2026-12-06 07:00 | 2026-12-06 07:00 | Route South | Example Lease D | WT | 1 of 2 | 130 | OVERFLOW |
| 2 | P1 | 2026-12-06 07:00 | 2026-12-06 07:00 | Route South | Example Lease D | WT | 2 of 2 | 130 | OVERFLOW |
| 3 | P1 | 2026-12-06 07:00 | 2026-12-07 02:45 | Route South | Example Lease C | WT | 1 of 2 | 130 | HAUL_NOW |
| 4 | P1 | 2026-12-06 07:00 | 2026-12-07 02:45 | Route South | Example Lease C | WT | 2 of 2 | 19 | HAUL_NOW |
| 5 | P1 | 2026-12-06 19:00 | 2026-12-07 22:00 | Route North | Example Lease A | WT | 1 of 2 | 130 | AT_RISK |
| 6 | P1 | 2026-12-06 19:00 | 2026-12-07 22:00 | Route North | Example Lease A | WT | 2 of 2 | 80 | AT_RISK |
| 7 | P2 | 2026-12-08 02:12 | 2026-12-10 11:48 | Route North | Example Lease B | WT1 | 1 of 3 | 130 | SOON |

(Loads 8 and 9 are the rest of Example Lease B WT1.) The markdown also groups the same loads by route and lease so one truck can combine stops.

With `--grok`, a live run (grok-4.3, Dec 6 2026) added this note at the top of `dispatch.md`:

```text
- P1 loads due first by 2026-12-06 07:00: two loads on Route South at Example Lease D (both OVERFLOW, at or above the overflow line now) and two loads on Route South at Example Lease C (both HAUL_NOW).
- Two P1 loads due by 2026-12-06 19:00 on Route North at Example Lease A (both AT_RISK, reaches the overflow line 2026-12-07 22:00 before next pickup 2026-12-08 07:00).
- P2 loads due later on Route North at Example Lease B (three loads, all SOON).
- Loads share Route South at Leases D and C; loads share Route North at Leases A and B. Human check needed on all overflow and AT_RISK notes.
```

The prompt tells Grok to use only the rows it's given and never to say anything was sent or scheduled. The note is labeled AI-generated in the file, so check it against the table.

## Example: ticket reconciliation

`water-haul-copilot match examples/tickets.csv examples/swd_receipts.csv --gauges examples/gauge_history.csv --tanks examples/tanks.csv` finds all 11 problems planted in the synthetic data (`examples/sample_output/report.md`):

| Severity | Date | Ticket | Lease | Tank | Check | Detail |
|---|---|---|---|---|---|---|
| high | 2026-12-02 | 7001 | Example Lease A | WT | duplicate_ticket | ticket listed more than once (same volume: 130 and 130 bbl); don't pay twice |
| high | 2026-12-03 | 7002 | - | - | duplicate_receipt | SWD receipt for this ticket appears twice (Example SWD 2, 130 and 130 bbl); disposal may be billed twice |
| high | 2026-12-03 | 7003 | Example Lease D | WT | volume_mismatch | ticket 130 bbl vs SWD receipt 118 bbl at Example SWD 1 (-12.0 bbl, allowed 3.9) |
| high | 2026-12-04 | 7005 | Example Lease E | WT | over_capacity | ticket says 165 bbl, more than a 130 bbl truck holds; check the ticket or the truck size |
| high | 2026-12-05 | 7004 | Example Lease B | WT1 | missing_receipt | no SWD receipt for 130 bbl sent to Example SWD 1 |
| medium | 2026-12-03 | 7002 | Example Lease C | WT | drop_mismatch | ticket(s) total 130 bbl but WT fell 100.8 bbl (allowed 13.0); fall plus estimated production |
| medium | 2026-12-04 | - | Example Lease B | WT2 | drop_no_ticket | WT2 fell 100 bbl with no haul ticket logged |
| medium | 2026-12-05 | 7004 | Example Lease B | WT1 | ticket_no_drop | ticket(s) total 130 bbl but no matching fall in the WT1 gauges around that date |
| medium | 2026-12-05 | 7006 | Example Lease E | WT | swd_mismatch | ticket says Example SWD 2; receipt is from Example SWD 1 |
| medium | 2026-12-05 | 7007 | Example Lease E | WT | possible_duplicate | same lease, tank, date and volume as ticket 7006; check it isn't a re-keyed duplicate |
| medium | 2026-12-05 | 7099 | - | - | orphan_receipt | SWD receipt (Example SWD 1, 130 bbl) has no matching haul ticket |

Ticket 7002 is the interesting one: the hauler billed 130 bbl and the disposal well received 130 bbl, so ticket and receipt agree, but the tank only gave up about 100. Only the gauge check catches that.

## Example: Grok reading driver notes

Input (`examples/driver_notes.txt`, last three lines shown):

```text
dec 4 example lease e wt  ticket 7005 165 bbl example swd 2  truck 15 (filled her up)
dec 5 Example Lease B WT1 130 bbl ticket 7004 Example SWD 1
dec 5 example lease e water tank - two loads today, tkt 7006 and tkt 7007, 120 each, example swd 2
call the dispatcher about the road on the east side
```

Output from a live run of `water-haul-copilot match examples/driver_notes.txt examples/swd_receipts.csv --notes --engine grok --year 2026 ...` (grok-4.3, Dec 6 2026; full file in `examples/driver_notes.grok_output.csv`):

```csv
ticket,date,lease,tank,bbl,swd,truck,note
7005,2026-12-04,Example Lease E,WT,165,Example SWD 2,15,filled her up
7004,2026-12-05,Example Lease B,WT1,130,Example SWD 1,,
7006,2026-12-05,Example Lease E,WT,120,Example SWD 2,,
7007,2026-12-05,Example Lease E,WT,120,Example SWD 2,,
,,,,,,,call the dispatcher about the road on the east side
```

Grok split "two loads" into two tickets. The offline regex parser handles the standard one-load-per-line shorthand, but on that line it keeps only the first ticket, leaves the volume blank and says why in the note (`line mentions 2 tickets (7006, 7007); split into one row per load`), so the reconciliation flags it for a person instead of quietly losing a load. Text that isn't a load is kept as a note row, never dropped. Always review parsed tickets (`--save-tickets` writes them out) before relying on the result.

## File formats

**Gauge history** (`forecast`, `loads`, `match --gauges`): either a [pumper-copilot](https://github.com/JonMorenotx/pumper-copilot) gauge sheet (`date,lease,record,tank,well,kind,feet,inches,...`; the `record=tank`, `kind=water` rows are used), or a simple CSV: `date,lease,tank` plus `level_bbl` or `level_in` (total inches). `date` is `YYYY-MM-DD` or `YYYY-MM-DD HH:MM`. A date with no time is assumed to be a 07:00 gauge (`--gauge-time`).

**tanks.csv**: `lease,tank,capacity_bbl,height_ft[,route][,haul_pct]`. Barrels per inch is `capacity_bbl` divided by the height in inches, a straight-line estimate (see below). `route` groups leases for trip planning. `haul_pct` overrides `--haul-pct` for that tank.

**tickets.csv**: `ticket,date,lease,tank,bbl[,swd][,truck][,note]`. **SWD receipts**: `ticket,date,swd,bbl[,note]`. Tickets and receipts are paired by ticket number.

**Settings** (flags): `--haul-pct 80` and `--max-pct 95` (percent of capacity), `--window-days 14` of history for the fill rate, `--horizon-hours 48` for "soon", `--truck-bbl 130`, `--floor-pct 10` (how far each tank is pulled down), `--plan-hours 72`. For `match`: `--vol-tol 3` bbl or `--vol-tol-pct 3`, `--drop-tol 10` bbl or `--drop-tol-pct 10` (whichever is larger), `--truck-tol-pct 5`, `--min-drop 15`. The defaults are starting points, not industry standards. Set them for your tanks, trucks and contracts.

## How the forecast works, and where it's wrong

- **Fill rate** is the total rise divided by the elapsed time across consecutive gauges that did not fall, over the last 14 days. A fall means a truck pulled water, so that interval is skipped. A tank with only one gauge, or no interval without a haul, gets `NO_DATA`.
- **It assumes steady production.** A new well, a well coming back on, a frac flowback or a rain-driven tank all break a straight line. If the last gauge is stale (over 36 hours before the forecast time), the level is extrapolated and the note says so.
- **Barrels from inches is linear.** Real tanks have cone bottoms, deadwood, tilt and shell thickness. Use real strapping numbers for `capacity_bbl` and `height_ft`, or give levels in barrels directly with `level_bbl`.
- **Tank drop checks** add the estimated production over the interval back to the gauge fall, because the tank kept filling while the truck was there. That is an estimate, which is why the default tolerance is generous.
- **A pickup is only a pickup.** `--next-pickup` is one date for all tanks; it doesn't know your actual trucking schedule.

## Running the tests

```bash
pytest -q
```

The tests run without an API key and never call the real API. Grok calls are mocked, including checks that the key never appears in errors or output. CI runs them on Python 3.9, 3.11 and 3.13.

## Roadmap

- Per-route pickup schedules instead of one `--next-pickup`
- A hauler-facing view of the same call list
- Disposal well capacity and queue limits in the load plan
- Photo of a paper haul ticket to ticket CSV (Grok image input)
- Monthly water-hauling cost rollup by lease

Ideas and pull requests are welcome, especially gauge and ticket export formats you'd like supported (with synthetic data only).

## Privacy and security

- Data is sent to xAI only when you use `--grok`, `--grok-summary` or the Grok ticket parser. Requests set `store: false`. Use `--engine regex` and skip the Grok flags to keep everything local.
- `XAI_API_KEY` is read from the environment and never printed, logged or written to output files.
- This tool never contacts a hauler, disposal well or anyone else. Dispatch sheets are drafts for a person to send.
- Don't commit real lease, ticket or receipt data to a public fork.

## Disclaimer

water-haul-copilot is an independent open-source project. It is **not affiliated with, endorsed by, or connected to** the Railroad Commission of Texas, any state regulator, xAI, or any trucking, disposal-well, SCADA or oilfield software vendor. It is a planning and bookkeeping aid. It is **not for safety-critical or regulatory use**: don't rely on it to prevent spills or to meet disposal reporting rules. Forecasts are estimates, so verify tank levels and volumes yourself and check against official tickets and the disposal well's records. No warranty; see [LICENSE](LICENSE).
