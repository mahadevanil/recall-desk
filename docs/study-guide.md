# Study guide

Claude wrote this first version. Interviewers will dig until they find out what you did yourself,
so do the tasks below before it goes on your resume.

## Read in this order
1. `contracts.py`, `ingest.py`: how bad data is handled
2. `retrieval.py`: BM25 and rank fusion, written out in full
3. `answer.py`: `validate` is the most important function here
4. `agent.py`: start at `decide`, then `recover`
5. `tests/test_agent.py`: each crash test is an interview story

## Build these yourself

| # | Task | Done when |
|---|---|---|
| 1 | Load real recalls for five cars. Write 50 questions from them, 25 dev and 25 test | `eval` runs on your file |
| 2 | Raise correct answers with embeddings or a reranker. Tune on dev only | 85% on test, wrong answers at or below 5% |
| 3 | Connect a model and compare it with the no-model baseline | A table of quality, latency and cost |
| 4 | Deploy to Cloud Run with Postgres | Public URL with real login |
| 5 | Build the Next.js front end from your plan | Same API, no demo keys in the page |
| 6 | Trace each request through search and model | You can explain one slow request |

## Rebuild from a blank file, 45 minutes each
Retry with backoff and jitter. A token bucket. BM25. An idempotent upsert.

## Questions to answer out loud
1. Why filter by vehicle before ranking instead of after?
2. Ranking is 100% right but only 70% of answers are. Where do the rest go?
3. The power fails just after a reviewer clicks approve. What happens?
4. Why is prompt injection not solved by the detector?
5. A client says "just let it send the reply by itself". What do you say?
6. What breaks first at 100 times the traffic?
7. Why did the tests pass on SQLite and fail on Postgres?
8. Why should nobody trust the numbers in the README yet?
