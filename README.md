<picture>
  <source media="(max-width: 543.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/hero-narrow-dark.svg">
  <source media="(max-width: 543.98px)" srcset="docs/readme/hero-narrow-light.svg">
  <source media="(max-width: 1011.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/hero-mid-dark.svg">
  <source media="(max-width: 1011.98px)" srcset="docs/readme/hero-mid-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/hero-wide-dark.svg">
  <img src="docs/readme/hero-wide-light.svg" alt="Recall Desk: a recall assistant for car service agents. Animation: the customer&#x27;s words go through a vehicle filter (make, model and year, applied before ranking), are ranked with BM25 and character trigrams, become an answer that cites a recall behind every sentence or says no matching recall, and reach a second reviewer, who must approve before the action runs once." width="100%">
</picture>

[![ci](https://github.com/mahadevanil/recall-desk/actions/workflows/ci.yml/badge.svg)](https://github.com/mahadevanil/recall-desk/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![LangGraph](https://img.shields.io/badge/workflow-LangGraph-6f42c1)
![Data](https://img.shields.io/badge/data-NHTSA%20public-lightgrey)
![License](https://img.shields.io/badge/license-MIT-green)

**A recall assistant for car service agents.** The agent types what a customer said about their car.
Recall Desk finds the safety recalls for *that exact vehicle*, answers with a citation behind every
sentence, says so when nothing matches, and proposes a next step that a **second person** must
approve before anything runs.

> Built around one idea: a language model will make mistakes, so the system is designed so those
> mistakes cannot reach the customer.

<picture>
  <source media="(max-width: 543.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/glance-narrow-dark.svg">
  <source media="(max-width: 543.98px)" srcset="docs/readme/glance-narrow-light.svg">
  <source media="(max-width: 1011.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/glance-mid-dark.svg">
  <source media="(max-width: 1011.98px)" srcset="docs/readme/glance-mid-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/glance-wide-dark.svg">
  <img src="docs/readme/glance-wide-light.svg" alt="At a glance, from a live load of one vehicle, the 2020 Honda Civic: 5 recalls; 242 complaints fetched, 239 stored and 3 quarantined and still under review; and 45 tests, run on SQLite and Postgres 16." width="100%">
</picture>

---

## The problem

Service agents search recall notices by hand while the customer waits. Two things go wrong:

| Failure | Effect on the customer |
|---|---|
| A recall that applies is **missed** | They keep driving an unsafe car |
| A recall for a **different car** is quoted | They are confused, or come in for nothing |

The client in [`docs/client-brief.md`](docs/client-brief.md) is invented. The recall and complaint
data is real and public, from the US National Highway Traffic Safety Administration (NHTSA).

## How it works

<picture>
  <source media="(max-width: 543.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/flow-narrow-dark.svg">
  <source media="(max-width: 543.98px)" srcset="docs/readme/flow-narrow-light.svg">
  <source media="(max-width: 1011.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/flow-mid-dark.svg">
  <source media="(max-width: 1011.98px)" srcset="docs/readme/flow-mid-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/flow-wide-dark.svg">
  <img src="docs/readme/flow-wide-light.svg" alt="How it works, in three stages. Ingest: the NHTSA API gives recalls and complaints; a data contract sends valid records to SQLite or Postgres and broken ones to quarantine. Answer: filter to one vehicle, rank with BM25 and trigrams, and check that the cited draft passes validate; if it does, a cited answer, and with no match, the answer says no matching recall. Act: a rule-based proposal goes to a second reviewer; approved, the action is recorded once under an idempotency key; rejected, the case is closed." width="100%">
</picture>

<details>
<summary>Same diagram in Mermaid</summary>

```mermaid
flowchart LR
  subgraph Ingest
    N[NHTSA API<br/>recalls + complaints] --> C{Data contract}
    C -->|valid| D[(SQLite or Postgres)]
    C -->|broken| Q[(Quarantine)]
  end
  subgraph Answer
    D --> F[Filter to one vehicle] --> R[Rank: BM25 + trigrams]
    R --> V{Cited draft passes validate?}
    V -->|yes| A[Cited answer]
    V -->|no match| X[Say 'no matching recall']
  end
  subgraph Act
    A --> P[Rule-based proposal] --> H{Second reviewer}
    H -->|approve| O[Action recorded once<br/>idempotency key]
    H -->|reject| Z[Case closed]
  end
```

</details>

### 1. Ingest: load real data without trusting it

<picture>
  <source media="(max-width: 543.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/ingest-narrow-dark.svg">
  <source media="(max-width: 543.98px)" srcset="docs/readme/ingest-narrow-light.svg">
  <source media="(max-width: 1011.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/ingest-mid-dark.svg">
  <source media="(max-width: 1011.98px)" srcset="docs/readme/ingest-mid-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/ingest-wide-dark.svg">
  <img src="docs/readme/ingest-wide-light.svg" alt="Ingest. Records are fetched for one vehicle, with retries and backoff, and checked against a Pydantic contract. A record that fails becomes a quarantine row, keyed by a hash of the raw record, with personal data redacted. A record that passes is inserted if its key is new, unchanged if the key exists with the same content hash, and updated if the content hash is new. Then a reconciliation check: inserted plus updated plus unchanged plus quarantined must equal fetched. If not, the whole load rolls back; if so, it commits and the run is logged. On the live 2020 Honda Civic load the second run inserted 0, with 239 complaints unchanged." width="100%">
</picture>

<details>
<summary>Same diagram in Mermaid</summary>

```mermaid
flowchart TD
  F[Fetch for one vehicle<br/>retries + backoff] --> V{Pydantic contract}
  V -->|fails| Q[Quarantine row<br/>key = hash of raw record<br/>PII redacted]
  V -->|passes| K{Key already stored?}
  K -->|no| I[inserted]
  K -->|yes, same content hash| U[unchanged]
  K -->|yes, new content hash| UP[updated]
  I & U & UP & Q --> REC{inserted + updated + unchanged<br/>+ quarantined == fetched?}
  REC -->|no| FAIL[Roll back the whole load]
  REC -->|yes| RUN[Commit + log the run]
```

</details>

- **Idempotent:** running the same load twice changes nothing. On the live 2020 Honda Civic load,
  the second run reported `inserted: 0`, with 239 complaints `unchanged`.
- **Nothing silently lost:** every fetched record is counted in exactly one bucket, or the
  transaction rolls back.
- **No personal data:** VINs are dropped. Emails and phone numbers are redacted before anything is stored.

### 2. Retrieval: the wrong car is impossible, not unlikely

<picture>
  <source media="(max-width: 543.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/retrieval-narrow-dark.svg">
  <source media="(max-width: 543.98px)" srcset="docs/readme/retrieval-narrow-light.svg">
  <source media="(max-width: 1011.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/retrieval-mid-dark.svg">
  <source media="(max-width: 1011.98px)" srcset="docs/readme/retrieval-mid-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/retrieval-wide-dark.svg">
  <img src="docs/readme/retrieval-wide-light.svg" alt="Retrieval. All recalls pass through a vehicle filter on make, model and year before any ranking, so another car&#x27;s recall is never a candidate. The customer&#x27;s words are tokenised and stemmed, then ranked two ways: BM25 for exact words and character trigrams for typos and word parts. Reciprocal rank fusion with k = 60 combines them. If coverage is at least 0.34, the top recalls are returned; otherwise, no match." width="100%">
</picture>

<details>
<summary>Same diagram in Mermaid</summary>

```mermaid
flowchart LR
  Q[Customer words] --> T[Tokenise + stem]
  DB[(All recalls)] --> VF[Vehicle filter<br/>make + model + year]
  VF --> B[BM25<br/>exact words]
  VF --> G[Character trigrams<br/>typos, word parts]
  T --> B & G
  B & G --> RRF[Reciprocal rank fusion<br/>k = 60]
  RRF --> TH{coverage ≥ 0.34?}
  TH -->|yes| HITS[Top recalls]
  TH -->|no| NONE[No match]
```

</details>

The vehicle filter runs **before** ranking, so another car's recall is never a candidate at all.
BM25 and trigrams need no GPU or API, are easy to explain, and give embeddings a baseline to beat.

### 3. Answering: cite or stay silent

- Every claim carries the recall number it came from.
- `validate` rejects a draft that cites a recall it was not given, or whose words are not supported by
  the source text. A rejected model draft is thrown away and the recall text is shown instead.
- Owner complaints are shown only as context. They are unverified and can carry injected
  instructions, so they **never** support an answer.
- With no good match the answer is "no matching recall found". It is **never** "your car is clear".
- An optional language model, set up through `RD_LLM_*` for any OpenAI-compatible endpoint including
  local Ollama, only rewords. It goes through the same `validate`.

### 4. The case workflow: a human approves, the action runs once

<picture>
  <source media="(max-width: 543.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/case-narrow-dark.svg">
  <source media="(max-width: 543.98px)" srcset="docs/readme/case-narrow-light.svg">
  <source media="(max-width: 1011.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/case-mid-dark.svg">
  <source media="(max-width: 1011.98px)" srcset="docs/readme/case-mid-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/case-wide-dark.svg">
  <img src="docs/readme/case-wide-light.svg" alt="The case workflow. The agent opens a case: researching. With an answer and a rule-based proposal it becomes pending. A different reviewer approves it, and the action is written to the outbox once: done. Or the reviewer rejects it. Pending is a LangGraph interrupt: the state is checkpointed, so a restart resumes there and loses nothing." width="100%">
</picture>

<details>
<summary>Same diagram in Mermaid</summary>

```mermaid
stateDiagram-v2
  [*] --> researching: agent opens case
  researching --> pending: answer + rule-based proposal
  pending --> approved: a different reviewer approves
  pending --> rejected: reviewer rejects
  approved --> done: action written to outbox once
  rejected --> [*]
  done --> [*]
  note right of pending
    LangGraph interrupt.
    State is checkpointed, so a restart
    resumes here and loses nothing.
  end note
```

</details>

| Guarantee | How |
|---|---|
| A model never chooses an action | Fixed rules map the evidence to a proposal |
| No self-approval | The reviewer must not be the person who opened the case |
| Two reviewers can't both win | The status check is inside the `UPDATE ... WHERE status = 'pending'` |
| A retry can't run an action twice | Outbox row keyed by `case_id:action_type`, written with `ON CONFLICT DO NOTHING` |
| A crash loses no case | `recover()` runs at startup and finishes cases stuck between steps |

## Safety rules at a glance

| Mistake | What stops it |
|---|---|
| Another car's recall | Filter by vehicle before ranking |
| A made-up claim | Every sentence cites a retrieved recall; failed drafts are discarded |
| A false "all clear" | Only "no match" is allowed |
| The AI acting alone | A second human approves, never the case opener |
| A double booking | Idempotency key on the action |
| Prompt injection through complaints | Complaints never count as evidence |
| Leaking personal data | VINs dropped, emails and phones redacted |

## Quality gate

`recalldesk eval` scores golden questions split into `dev` (for tuning) and `test` (held out). CI
fails the build if any threshold in [`evals/thresholds.json`](evals/thresholds.json) is missed:

| Metric | Threshold |
|---|---|
| Right recall in top 3 | ≥ 95% |
| Correct cited answer | ≥ 65% |
| Correctly said "no match" | ≥ 95% |
| **Wrong answer given** | **≤ 5%** |
| Citations that are valid | 100% |

<picture>
  <source media="(max-width: 543.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/gate-narrow-dark.svg">
  <source media="(max-width: 543.98px)" srcset="docs/readme/gate-narrow-light.svg">
  <source media="(max-width: 1011.98px) and (prefers-color-scheme: dark)" srcset="docs/readme/gate-mid-dark.svg">
  <source media="(max-width: 1011.98px)" srcset="docs/readme/gate-mid-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/gate-wide-dark.svg">
  <img src="docs/readme/gate-wide-light.svg" alt="Quality gate, on the bundled, invented test split with no language model. Right recall: the gate asks for the right recall in the top 3 at least 95% of the time; the reported result is ranked first 100%. Correct cited answer: 70% on test and 83% on dev, against a gate of at least 65%. Correctly said no match: 100%, gate at least 95%. Wrong answer given: 0%, gate at most 5%. Citations that are valid: gate 100%, result not reported. On dev, a looser threshold raised correct answers from 83% to 96% but gave wrong answers to 9% of questions. These invented, small data show the system and its gate work, and say nothing yet about accuracy on real recalls." width="100%">
</picture>

Current result on the **bundled, invented** test split, with no language model:

| Measure | Result |
|---|---|
| Right recall ranked first | 100% |
| Correct cited answer | 70% (83% on dev) |
| Wrong answer given | 0% |
| Correctly said "no match" | 100% |

> **Read these with care.** The bundled vehicles, recalls and questions are invented and small, and
> one author wrote both the data and the questions. They show the system and its gate work. They say
> nothing yet about accuracy on real recalls. A real-data question set is in progress.

The trade-off is deliberate. On dev, a looser threshold raised correct answers from 83% to 96% but
gave wrong answers to 9% of questions. Recall Desk prefers "no match" plus a human to a confident guess.

## Run it (Windows PowerShell, Python 3.11+)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
recalldesk ingest          # load the bundled fixture data
recalldesk serve           # http://127.0.0.1:8000
```

| Task | Command |
|---|---|
| Lint + tests | `ruff check .` then `pytest` |
| Quality gate | `recalldesk eval --split test` |
| Real NHTSA data | `recalldesk ingest --vehicle HONDA:CIVIC:2020` |
| MCP server (read-only tools) | `python -m recalldesk.mcp_server` |

CI runs lint, the tests on both **SQLite and Postgres 16**, the quality gate, and a Docker build.

### Settings

| Variable | Default | Purpose |
|---|---|---|
| `RD_DATABASE_URL` | `sqlite:///recalldesk.db` | SQLite or `postgresql://` |
| `RD_CHECKPOINT_PATH` | `checkpoints.db` | Saved workflow state (SQLite only) |
| `RD_API_KEYS` | demo keys | `name:key:role`, comma separated |
| `RD_ENV` | `dev` | `prod` refuses to start with demo keys |
| `RD_RATE_PER_MINUTE` | `60` | Requests per user |
| `RD_LLM_BASE_URL`, `RD_LLM_MODEL`, `RD_LLM_API_KEY` | unset | Optional OpenAI-compatible model |

## Project layout

```
src/recalldesk/
  contracts.py   validate each NHTSA record
  source.py      live API with retries, and fixtures
  ingest.py      idempotent load, quarantine, reconciliation
  retrieval.py   vehicle filter, BM25, trigrams, rank fusion
  answer.py      cited answers, abstaining, optional model, validate
  evaluate.py    golden questions and the release gate
  agent.py       LangGraph case workflow, approval, crash recovery
  api.py         FastAPI HTTP API (+ page.html demo page)
  mcp_server.py  read-only MCP tools: list_recalls, ask_recalls
  safety.py      PII redaction and urgency flags
```

## Status and limits

- **Works:** ingest, retrieval, cited answers, approval workflow, HTTP API, MCP tools, 45 tests.
- **Real data:** a live load of one vehicle (2020 Honda Civic: 5 recalls; 242 complaints fetched, 239 stored,
  3 quarantined and still under review).
- **Not yet:** a real-data evaluation set, a connected language model, deployment, real login. The
  demo page signs in with demo keys and is for local use only.
- **Retrieval limit:** without embeddings, paraphrases such as "lights" for "lamps" can be missed.

More: [decisions and trade-offs](docs/decisions.md) · [client brief](docs/client-brief.md) ·
[handover / runbook](docs/handover.md)

## License

[MIT](LICENSE)
