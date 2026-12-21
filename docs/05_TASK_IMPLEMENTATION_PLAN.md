# Task & Implementation Plan

**Working environment:** Google Antigravity\
**Execution rule:** one milestone at a time; tests and acceptance
evidence before moving forward.

## 1. Delivery sequence

1.  Repository and environment.
2.  Database, migrations and dataset ingestion.
3.  Authentication and evaluation token.
4.  Commerce API.
5.  MCP server.
6.  Genie agent and frontend.
7.  Safety and evaluation.
8.  Genie Party.
9.  Voice/Hinglish and context-aware suggestions.
10. Deployment, README and walkthrough.

## 2. Milestones

### S0 --- Repository foundation

Create folders, Python/Node environments, `.env.example`, `.gitignore`,
Docker Compose, health endpoints and README skeleton. **Done:** services
start; secrets ignored; initial commit exists.

### S1 --- Database and ingestion

Create SQLAlchemy models and migrations; import restaurants/dishes;
preserve IDs; parse booleans/allergens; validate counts, uniqueness and
FKs; make import idempotent. **Done:** 120 restaurants, 3,000 dishes,
six cities, 25 dishes per restaurant; validation passes.

### S2 --- Authentication/profile

Signup/login, bearer auth, exact `POST /api/eval/token`, fresh user per
token request, profile and ownership. **Done:** eval token works with
protected REST and MCP; cross-user access denied.

### S3 --- Commerce API

Restaurant search/menu, cart, dietary/allergen validators,
closed-restaurant rejection, ETA, preview, order, tracking, cancellation
and simulator. **Done:** positive/negative tests;
invalid/expired/replayed/stale confirmations rejected; ₹2,000 approval
guard works.

### S4 --- MCP server

Pin tested MCP Python SDK; Streamable HTTP `/mcp`; bearer auth; eight
typed tools; connect to Commerce API; test using MCP Inspector or real
client. **Done:** external MCP client connects; all tools visible; user
isolation and confirmation tests pass.

### S5 --- Genie agent and web app

Streaming chat, visible tool trace, real MCP client, Gemini
orchestration, conversation state, clarification, cart and preview UI.
**Done:** end-to-end order through MCP; explicit confirmation; UI
matches backend state.

### S6 --- Evaluation and safety

Harness over intents; run at least 25, target all 40. Record success,
violations, average calls, latency and estimated model cost. Add
adversarial tests for prompt injection, cross-user confirmation,
expiry/replay, cart mutation, closed restaurant, allergen change and
concurrent confirmation. **Done:** reproducible results in README;
safety failures separate from task failures.

### S7 --- Genie Party

Group create/join/invite, host/guest permissions, preference chips,
group conflict scan, budgets, lock/snapshot, real-time updates and host
checkout through normal confirmation. **Done:** permissions,
concurrency, lock and safety tests pass.

### S8 --- Voice/Hinglish/context

Speech input/output, Hinglish, text fallback, time suggestions and
optional weather source. **Done:** voice uses same MCP tools and
confirmation rules; context cannot override safety.

### S9 --- Deployment/submission

Deploy frontend/API/MCP/database; verify Streamable HTTP; configure
secrets; finish docs and 15--20 minute walkthrough. **Done:** fresh
clone/deployment works; no secrets committed; demo proves all three
deliverables.

## 3. Antigravity prompt template

> You are working on Twiggy Genie. Read
> `docs/01_PRODUCT_REQUIREMENTS.md`,
> `docs/02_AGENT_RULES_REPO_GUIDE.md`, `docs/03_ARCHITECTURE_DESIGN.md`,
> and `docs/04_DATA_API_CONTRACTS.md` before coding.
>
> Current milestone: \[MILESTONE\]
>
> Task: \[ONE CONCRETE TASK\]
>
> Inspect the current repository and relevant tests first. Do not
> rewrite unrelated modules. Preserve the three-deliverable
> architecture: Commerce API owns business rules; MCP server exposes
> authenticated typed tools; Genie agent uses a real MCP client.
> Implement the smallest complete change, add success/failure tests, run
> tests, and report files changed, exact commands/results, API/schema
> impacts and remaining risks. Do not invent results or bypass
> security/confirmation.

## 4. First Antigravity task --- S0.1

> Inspect the current Twiggy Genie repository. Do not implement business
> features yet. Create proposed top-level folders for `commerce-api`,
> `mcp-server`, `genie-agent`, `frontend`, `data`, `scripts`,
> `evaluations` and `docs`. Add safe `.gitignore`, `.env.example`, root
> README skeleton and local PostgreSQL Docker Compose configuration. Do
> not move/delete supplied dataset files without checking current
> locations. Add minimal health endpoints only if service skeletons do
> not exist. Run available checks and report exact results. Preserve
> existing user work.

Review the diff before accepting.

## 5. Work tracking

Maintain task ID, deliverable, description, priority, dependencies,
status and test evidence. Statuses: `TODO`, `IN_PROGRESS`, `BLOCKED`,
`IN_REVIEW`, `DONE`.

## 6. Highest risks

1.  MCP Streamable HTTP compatibility/auth.
2.  Exact eval-token contract.
3.  Confirmation lifecycle/replay prevention.
4.  Dataset IDs and idempotent ingestion.
5.  Prompt-injection resistance.
6.  Group ownership/concurrency.
7.  Agent tool loop and visible execution.

Do not spend early effort on visual polish while these are unproven.
