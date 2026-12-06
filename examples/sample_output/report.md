# Haul ticket vs SWD receipt reconciliation

8 tickets (925 bbl hauled), 8 SWD receipts, 6 matched (783 bbl received).
Tank-drop check: 4 ticket(s) compared with gauges, 3 skipped (no tank or no gauges around the date).

**11 exceptions**: 5 high, 6 medium, 0 low.

## Exceptions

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

---
A flag means "look at this", not "someone did something wrong". Confirm against the paper tickets and the disposal well's records before disputing a bill.
