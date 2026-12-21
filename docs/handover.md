# Handover

## Daily checks
- `GET /ready` returns 200 and a recall count.
- `ingest_runs` has a row for every vehicle. Each run must account for every record it fetched.
- New `quarantine` rows: read the reason. Many at once usually means the feed changed.

## When something breaks

| Sign | Likely cause | Do this |
|---|---|---|
| `/ready` returns 503 | No recalls loaded | Run `recalldesk ingest` |
| "schema changed" during a load | NHTSA changed its response | Stop loading, update `contracts.py`, add a test |
| Answers show "model draft not used" | Model is down or failing checks | Nothing urgent: agents still see recall text |
| Case stays "approved" | Crash before the action ran | Restart. Startup finishes it once |
| Quality gate fails | A change made answers worse | Do not release. Compare `failures` with the last good run |

## Rollback
Redeploy the previous image. There are no database migrations yet. Add Alembic before the first
schema change.

## Before real customers use it
- [ ] Replace demo keys and add real login
- [ ] Agree 50 or more questions with the client, using real recalls
- [ ] Connect the `actions` outbox to the client's booking system
- [ ] Name who owns incidents and who reviews urgent cases
- [ ] Schedule ingestion and alert when it fails
