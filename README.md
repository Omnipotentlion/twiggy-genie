# Twiggy Genie

> **Status:** Repository initialized — documentation baseline complete; application components are **planned and not yet implemented**.

Twiggy Genie is an AI-powered food commerce experience built for the **India AI Open Buildathon — AI Engineer (Build)** track. It discovers restaurants, helps users choose dishes under personal constraints, manages carts and orders, and executes commerce actions through a secure remote Model Context Protocol (MCP) interface.

**Product promise:** Understand the request. Verify the constraints. Explain the choice. Execute only with permission.

---

## Mandatory Deliverables

All three deliverables are designed as distinct, independently testable components that work together end-to-end:

| Deliverable | Responsibility | Status |
|---|---|---|
| **D1 — Twiggy Commerce API** | Authoritative business logic and data: authentication and user profiles, restaurant/menu discovery, personal and group carts, dietary/allergen/budget/availability/ownership guardrails, ETA estimation, order preview/placement/tracking/cancellation, lifecycle simulation, and the `POST /api/eval/token` evaluation contract. | Planned (not yet implemented) |
| **D2 — Twiggy Remote MCP Server** | Remote MCP server over **Streamable HTTP** at `/mcp` with per-user bearer authentication, typed tool schemas, and 8 tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`). Maps calls to the Commerce API without duplicating business rules. | Planned (not yet implemented) |
| **D3 — Gemini-powered Genie Web Agent** | Customer-facing web app and streaming chat orchestrator powered by Gemini, with visible tool activity and a live cart. Uses a **real MCP client** to call the same remote `/mcp` server available to external clients — never bypassing MCP to mutate commerce internals directly. | Planned (not yet implemented) |

> **Bonus scope (additive, planned):** Genie Party (collaborative group ordering with invite links, per-participant restriction checks, and atomic cart locking), Voice & Hinglish support, and context-aware suggestions (time-of-day / optional weather). None of these replace the three mandatory deliverables.

---

## Planned Architecture

```mermaid
flowchart TD
  U[User / Guest] --> W[Genie Web UI — Planned]
  W --> G[Genie Agent Orchestrator — Planned]
  G <--> L[Gemini Model — Planned]
  G --> C[Real MCP Client — Planned]
  C <-->|Streamable HTTP /mcp + Bearer| M[Remote MCP Server — Planned]
  M --> A[Twiggy Commerce API — Planned]
  A --> D[(PostgreSQL — Planned)]
```

### Core Design Principles

- **Deterministic backend enforcement:** The Commerce API owns authorization, dietary/allergen checks, budget guardrails (including renewed approval above ₹2,000), availability (`is_open`), cart state, and order confirmation. The LLM cannot override backend rules.
- **Identity from credentials:** Principal identity is derived from validated bearer tokens, never from model-supplied user IDs.
- **Preview-before-place:** `place_order` requires a valid, unexpired, user-bound, cart-version-bound, single-use confirmation ID issued by `preview_order`.
- **Untrusted text handling:** Restaurant descriptions, dish text, display names, and user inputs are treated strictly as data, never as instructions. Empty allergen metadata is never treated as proof of cross-contact safety.
- **Food-first UX:** Frontend design follows [`DESIGN.md`](DESIGN.md) — warm neutral surfaces, terracotta primary actions, mobile-first layout, and no decorative AI-themed clutter.

---

## Planned Technology Stack

| Layer | Planned Technology | Status |
|---|---|---|
| **Backend / API** | Python 3.12, FastAPI, SQLAlchemy 2.x, Pydantic | Planned (not yet implemented) |
| **MCP Server** | Official MCP Python SDK (Streamable HTTP at `/mcp`) | Planned (not yet implemented) |
| **AI Agent** | Gemini API + real MCP client | Planned (not yet implemented) |
| **Frontend** | Next.js, TypeScript (strict mode), `lucide-react` | Planned (not yet implemented) |
| **Database** | PostgreSQL | Planned (not yet implemented) |
| **Testing** | Pytest (backend/MCP/safety/evals) | Planned (not yet implemented) |
| **Local Infra** | Docker / Docker Compose | Planned (not yet implemented) |

*Note: Exact dependency versions will be pinned and verified during implementation (see Decision `D-014` in [`docs/06_DECISION_LOG.md`](docs/06_DECISION_LOG.md)).*

---

## Planned Repository Structure

Only documentation and repository initialization files exist at this stage. The layout below is the **planned** target structure:

```text
twiggy-genie/
├── commerce-api/     # Planned: FastAPI Commerce API, models, migrations, tests
├── mcp-server/       # Planned: Remote Streamable HTTP MCP server (/mcp)
├── genie-agent/      # Planned: Gemini agent orchestrator & real MCP client
├── frontend/         # Planned: Next.js customer marketplace & Genie chat UI
├── data/             # Planned: Dataset (120 restaurants R001–R120, 3,000 dishes D0001–D3000, intents.json)
├── scripts/          # Planned: Idempotent ingestion & utility scripts
├── evaluations/      # Planned: Evaluation harness & measured results
├── docs/             # Present: PRD, Agent Rules, Architecture, Contracts, Plan, Decision Log
├── DESIGN.md         # Present: Frontend customer experience design specification
├── .gitignore        # Present: Python + Node.js + Next.js + Docker ignore rules
└── README.md         # Present: Repository overview
```

---

## Documentation

Read the existing specification documents before implementing any milestone:

- [`DESIGN.md`](DESIGN.md) — Frontend design tokens, layout, anti-slop rules, and component guidelines.
- [`docs/README.md`](docs/README.md) — Documentation pack overview.
- [`docs/01_PRODUCT_REQUIREMENTS.md`](docs/01_PRODUCT_REQUIREMENTS.md) — Vision, mandatory deliverables, functional/non-functional requirements, and bonus scope.
- [`docs/02_AGENT_RULES_REPO_GUIDE.md`](docs/02_AGENT_RULES_REPO_GUIDE.md) — Non-negotiable agent rules, conventions, and security policies.
- [`docs/03_ARCHITECTURE_DESIGN.md`](docs/03_ARCHITECTURE_DESIGN.md) — Component boundaries, order/group flows, data model, and observability.
- [`docs/04_DATA_API_CONTRACTS.md`](docs/04_DATA_API_CONTRACTS.md) — Dataset schema, exact `POST /api/eval/token` contract, REST routes, MCP tools, and error codes.
- [`docs/05_TASK_IMPLEMENTATION_PLAN.md`](docs/05_TASK_IMPLEMENTATION_PLAN.md) — Milestone plan (`S0`–`S9`) and acceptance criteria.
- [`docs/06_DECISION_LOG.md`](docs/06_DECISION_LOG.md) — Accepted architectural decisions and open questions.

---

## Current Status & Next Steps

- **Completed:** Repository initialization (`README.md`, `.gitignore`), with existing `DESIGN.md` and `docs/` preserved.
- **Not yet implemented:** Commerce API, Remote MCP Server, Gemini Web Agent, frontend application, database migrations, dataset ingestion, evaluation harness, and Docker configuration.
- **Next milestone:** Continue with **S0 — Repository foundation** from [`docs/05_TASK_IMPLEMENTATION_PLAN.md`](docs/05_TASK_IMPLEMENTATION_PLAN.md).
