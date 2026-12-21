# Decisions

| Decision | Why | Cost |
|---|---|---|
| Filter by vehicle before ranking | Another car's recall is the most harmful mistake, and this makes it impossible | Nothing is found if the vehicle is typed wrongly |
| Prefer "no match" to a guess | On dev, a looser threshold raised correct answers from 83% to 96% but gave wrong answers to 9% of questions, up from 0% | More cases go to manual review |
| BM25 plus character trigrams, no embeddings | Runs anywhere, easy to explain, and gives embeddings a baseline to beat | Misses paraphrases such as "lights" for "lamps" |
| Owner complaints never support an answer | They are public, unverified and can carry injected instructions | They appear only as context |
| Fixed rules choose the action | Same evidence, same proposal; an injected message cannot pick one | New action types need code |
| Reviewer cannot decide their own case | Two people see every action | A lone reviewer is blocked |
| Outbox row keyed by case and action | A retry cannot run an action twice | A delivery worker is still needed |
| Quarantine bad rows | One bad record should not stop a load or vanish | Someone must check the quarantine |
| Drop NHTSA demo products, keep the complaint | Real complaints arrived with an extra "ODI Demo Co" test vehicle (year 9999) attached; the complaint itself is valid | The rule matches one exact name; if NHTSA renames it, those complaints go back to quarantine |
| Keep complaints with no description in quarantine | A summary such as "UNKNOWN" says nothing, so it adds nothing as context | One real complaint per such case is left out |
| A record that passes after a contract change leaves quarantine | Quarantine should list only what is still broken | Matched by raw hash, so a record NHTSA has edited since is not matched |

## Quarantined complaints (2020 Honda Civic, Dec 2026)
The first live load quarantined 3 of 242 complaints. `recalldesk quarantine` grouped them into two
causes.

- **ODI 11763441 and 11553620: contract too strict.** Both are genuine Civic complaints (air
  conditioning blowing hot air, the infotainment screen freezing). Each also listed a second product
  from "ODI Demo Co", make "TBD", year 9999, which looks like NHTSA test data. Building a vehicle
  link for year 9999 failed, and the whole complaint was quarantined. The contract now drops products
  from that exact manufacturer only. Any other bad product still quarantines the record, so an
  unexpected fault is never hidden. A complaint with only demo products is still quarantined. After a
  reload, both complaints are stored and linked only to the 2020 Civic.
- **ODI 11657076: record really bad.** Its summary is "UNKNOWN", below the 10-character minimum.
  It stays in quarantine.

The quarantine reason for the first cause said only `year: Input should be less than or equal to
2100`. It did not name the failing product, which made the cause look like a bad Civic year.

## Date formats
Live recall records have shown day-first dates (25/03/2021). Complaints use month first. The parser
assumes that per feed. A date such as 03/04/2021 cannot be proved either way, so check a few against
the NHTSA website before relying on them.

## A bug that only Postgres showed
Approved cases ran their action but stayed "approved". The code read `rowcount` after an
`ON CONFLICT DO NOTHING` insert. SQLite returned 1, Postgres returned -1. The fix uses `RETURNING`,
and CI now runs the suite on both databases.

## Known limits
- The threshold and synonyms were tuned on 32 small, invented dev questions.
- The injection detector is a word pattern and can be evaded. Safety rests on approval, not on it.
- The support check compares words. It can miss a claim that reverses its source's meaning.
- The rate limiter counts per process. Several replicas need Redis.
- Urgency is judged by keywords, in English only.
