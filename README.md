# Twiggy Genie

Twiggy Genie is a full-stack multi-restaurant food delivery marketplace and AI ordering assistant built for the **India AI Open Buildathon — AI Engineer (Build)** track.

It enforces deterministic dietary, allergen, delivery-city, and checkout safety rules in the authoritative Commerce API while enabling natural-language discovery and cart preparation through a remote **Model Context Protocol (MCP)** server and Gemini-powered web companion.

> **Product promise:** Understand the request. Verify the constraints. Explain the choice. Execute only with permission.

---

## Implemented Deliverables

| Deliverable | Location | Port | Implemented Capabilities |
|---|---|---|---|
| **D1 — Commerce API** | [`commerce-api/`](commerce-api) | `8000` | FastAPI + SQLAlchemy 2.x + PostgreSQL 16 + Alembic (`0001`–`0004`). Catalog search (`120` restaurants, `3,000` dishes), customer signup/login/logout (`bcrypt` + HS256 JWT + `revoked_tokens`), `POST /api/eval/token`, `GET/PATCH /api/me`, single-restaurant cart with optimistic concurrency & dietary/allergen enforcement, checkout preview with hashed one-time confirmation tokens (`> ₹2,000` + saved-budget approvals), atomic order placement, customer cancellation, and authenticated operator order-lifecycle transitions (`PLACED` / `ORDER_PLACED` -> `ORDER_ACCEPTED` -> `PREPARING` -> `PACKED` -> `READY_FOR_PICKUP` -> `OUT_FOR_DELIVERY` -> `DELIVERED`, plus `REJECTED`, `CANCELLED`, `DELIVERY_FAILED`). |
| **D2 — Remote MCP Server** | [`mcp-server/`](mcp-server) | `8001` | Official MCP Python SDK (`mcp==2.4.1`) over **Streamable HTTP** at `/mcp` (`stateless_http=True`, `json_response=True`). Per-user Bearer JWT validation, forwarding identity strictly from validated tokens to Commerce API across 8 tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`). Verified with independent external MCP clients ([`docs/MCP_CLIENT_GUIDE.md`](docs/MCP_CLIENT_GUIDE.md)). |
| **D3 — Genie Agent & Web UI** | [`genie-agent/`](genie-agent), [`frontend/`](frontend) | `8002`, `3000` | **Genie Agent:** FastAPI + `google-genai` multi-model failover (`gemini-3.5-flash-lite`, `gemini-4-hydrogen`, `gemini-helium`), model pinning across tool calls, thought-signature preservation, real Streamable HTTP MCP client, fail-closed profile menu filtering, and server-side confirmation token isolation (autonomous `place_order` blocked). **Web UI:** Next.js 15 + TypeScript + Tailwind mobile-first app (`DESIGN.md` tokens), customer signup/login/logout + guest eval mode, cuisine/rating/price filters, local food photography ([attribution](frontend/public/images/ATTRIBUTION.md)), cart quantity steppers, itemized checkout preview, and real-timestamp post-order timeline. |

*Note: Voice ordering and collaborative group ordering are excluded from this release.*

---

## Architecture

```mermaid
flowchart TD
  U[Customer Browser] --> F[Next.js Web UI :3000]
  F --> G[Genie Agent BFF :8002]
  G <--> L[Gemini API]
  G --> C[Official MCP Client]
  E[External MCP Client] -->|Streamable HTTP /mcp + Bearer| M[Remote MCP Server :8001]
  C -->|Streamable HTTP /mcp + Bearer| M
  M --> A[Twiggy Commerce API :8000]
  G -->|Auth, Profile, Cart CRUD, Operator Proxy| A
  A --> D[(PostgreSQL 16 :5432)]
```

---

## Quick Start (Local Development + Docker Compose)

### 1. Environment Setup

Copy `.env.example` to `.env` and fill in your `GEMINI_API_KEY` and strong `JWT_SECRET_KEY` / `OPERATOR_API_KEY` values:

```bash
cp .env.example .env
```

Never commit `.env` or secrets. `.gitignore` excludes `.env`, `.env.*` (except `.env.example`), virtual environments, caches, and local databases.

### 2. Start PostgreSQL and Run Migrations + Seed

```bash
docker compose up -d postgres
cd commerce-api
python -m alembic upgrade head
cd ..
python scripts/seed_catalog.py
```

### 3. Start Commerce API (`:8000`) and Containerized Services (`:8001`, `:8002`, `:3000`)

Start the host Commerce API:

```bash
python -m uvicorn app.main:app --app-dir commerce-api --host 0.0.0.0 --port 8000
```

Start MCP Server, Genie Agent, and Frontend via Docker Compose:

```bash
docker compose up -d --build mcp-server genie-agent frontend
```

Verify health endpoints:
- Commerce API: `http://localhost:8000/health`
- Remote MCP Server: `http://localhost:8001/health` (MCP endpoint at `http://localhost:8001/mcp`)
- Genie Agent: `http://localhost:8002/health`
- Customer Web App: `http://localhost:3000`

---

## Testing & Verification

Run each service's test suite independently:

```bash
python -m pytest commerce-api/tests -q
python -m pytest mcp-server/tests -q
python -m pytest genie-agent/tests -q
```

Frontend typecheck and production build:

```bash
cd frontend
npm run typecheck
npm run build
```

Docker Compose config check:

```bash
docker compose config --quiet
```

M6 End-to-End Evaluation Benchmark (`evaluations/run_eval.py`):

```bash
python evaluations/run_eval.py
```

---

## Documentation

- [`DESIGN.md`](DESIGN.md) — Food-first UX, mobile-first layout, and color/typography tokens.
- [`docs/MCP_CLIENT_GUIDE.md`](docs/MCP_CLIENT_GUIDE.md) — Connecting external MCP clients to `/mcp`.
- [`frontend/public/images/ATTRIBUTION.md`](frontend/public/images/ATTRIBUTION.md) — Local cuisine & dish image sources and licensing.
- [`docs/`](docs/README.md) — Full PRD, architecture, API contracts, task plan, and decision log.
