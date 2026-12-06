# Draft water haul dispatch

As of 2026-12-06 07:00. Truck size assumed: 130 bbl. **DRAFT for a dispatcher to review. Nothing has been sent to anyone.**

**9 loads** across 2 route(s); 6 are priority 1. P1 = at/over the haul level, at risk of overflowing before the next pickup, or within 24 h of the overflow line. P2 = due within 48 h. P3 = later.

## Call list in priority order

| # | Pri | Due by | Must haul by | Route | Lease | Tank | Load | Est. bbl | Status |
|---|---|---|---|---|---|---|---|---|---|
| 1 | P1 | 2026-12-06 07:00 | 2026-12-06 07:00 | Route South | Example Lease D | WT | 1 of 2 | 130 | OVERFLOW |
| 2 | P1 | 2026-12-06 07:00 | 2026-12-06 07:00 | Route South | Example Lease D | WT | 2 of 2 | 130 | OVERFLOW |
| 3 | P1 | 2026-12-06 07:00 | 2026-12-07 02:45 | Route South | Example Lease C | WT | 1 of 2 | 130 | HAUL_NOW |
| 4 | P1 | 2026-12-06 07:00 | 2026-12-07 02:45 | Route South | Example Lease C | WT | 2 of 2 | 19 | HAUL_NOW |
| 5 | P1 | 2026-12-06 19:00 | 2026-12-07 22:00 | Route North | Example Lease A | WT | 1 of 2 | 130 | AT_RISK |
| 6 | P1 | 2026-12-06 19:00 | 2026-12-07 22:00 | Route North | Example Lease A | WT | 2 of 2 | 80 | AT_RISK |
| 7 | P2 | 2026-12-08 02:12 | 2026-12-10 11:48 | Route North | Example Lease B | WT1 | 1 of 3 | 130 | SOON |
| 8 | P2 | 2026-12-08 02:12 | 2026-12-10 11:48 | Route North | Example Lease B | WT1 | 2 of 3 | 130 | SOON |
| 9 | P2 | 2026-12-08 02:12 | 2026-12-10 11:48 | Route North | Example Lease B | WT1 | 3 of 3 | 20 | SOON |

## By route (for planning trips)

### Route South

- **Example Lease D**: 2 load(s), about 260 bbl
  - #1 P1 WT load 1 of 2: ~130 bbl, due 2026-12-06 07:00 (at or above the overflow line now)
  - #2 P1 WT load 2 of 2: ~130 bbl, due 2026-12-06 07:00 (at or above the overflow line now)
- **Example Lease C**: 2 load(s), about 149 bbl
  - #3 P1 WT load 1 of 2: ~130 bbl, due 2026-12-06 07:00
  - #4 P1 WT load 2 of 2: ~19 bbl, due 2026-12-06 07:00

### Route North

- **Example Lease A**: 2 load(s), about 210 bbl
  - #5 P1 WT load 1 of 2: ~130 bbl, due 2026-12-06 19:00 (reaches the overflow line 2026-12-07 22:00, before the next pickup 2026-12-08 07:00)
  - #6 P1 WT load 2 of 2: ~80 bbl, due 2026-12-06 19:00 (reaches the overflow line 2026-12-07 22:00, before the next pickup 2026-12-08 07:00)
- **Example Lease B**: 3 load(s), about 280 bbl
  - #7 P2 WT1 load 1 of 3: ~130 bbl, due 2026-12-08 02:12
  - #8 P2 WT1 load 2 of 3: ~130 bbl, due 2026-12-08 02:12
  - #9 P2 WT1 load 3 of 3: ~20 bbl, due 2026-12-08 02:12

---
Estimates come from a straight-line fill rate and each tank's capacity setting. Verify gauges and volumes before dispatching.
