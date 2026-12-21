# Architecture & Design Document

**Status:** Proposed baseline. Record changes in `06_DECISION_LOG.md`.

## 1. Goals

-   Commerce rules independent of LLM.
-   Stable authenticated MCP boundary.
-   Genie uses the same MCP tools as external clients.
-   Explicit user/group ownership.
-   Safe checkout against stale carts, replay and concurrent mutations.
-   Each deliverable independently testable.

## 2. System context

``` mermaid
flowchart TD
  U[User / Guest] --> W[Genie Web UI]
  W --> G[Genie Agent Orchestrator]
  G <--> L[Gemini Model]
  G --> C[Real MCP Client]
  C <-->|Streamable HTTP /mcp + Bearer| M[Remote MCP Server]
  M --> A[Twiggy Commerce API]
  A --> D[(PostgreSQL)]
```

The model interprets requests and selects tools. Backend validates every
operation. Model has no direct database access.

## 3. Responsibilities

### Commerce API

Owns auth/principal, profiles, restaurant/dish catalog, personal and
group carts, business rules, preview confirmations, order
placement/tracking/cancellation and simulator.

Suggested modules: `api/auth.py`, `restaurants.py`, `menus.py`,
`cart.py`, `orders.py`, `groups.py`; services for dietary, allergens,
ETA, checkout and group orders.

### MCP server

Owns Streamable HTTP `/mcp`, bearer authentication, typed tool
definitions, mapping calls to authenticated Commerce API operations and
structured errors. It must not duplicate business rules or own a
separate database model.

### Genie agent/frontend

Owns streaming chat, conversation context, clarification, MCP client
invocation, visible tool trace, live cart, voice/Hinglish and Genie
Party UI. Agent must not directly mutate commerce data outside MCP tool
execution.

## 4. Individual order sequence

1.  User sends message.
2.  Agent loads authenticated session context.
3.  Model extracts intent/constraints.
4.  Agent invokes MCP tool.
5.  MCP validates bearer identity and typed arguments.
6.  Commerce API applies deterministic rules.
7.  Agent explains options or asks one clarification.
8.  Agent calls `preview_order`.
9.  Backend creates short-lived confirmation bound to user and cart
    snapshot.
10. Agent asks for explicit approval.
11. On approval, agent calls `place_order` with confirmation ID.
12. Backend validates/consumes confirmation atomically and creates
    order.

## 5. Data model

Core tables: - `users`, `user_allergens` - `restaurants`, `dishes` -
`carts`, `cart_items` - `orders`, `order_items`, `order_events` -
`checkout_confirmations`

Group tables: - `group_orders`, `group_participants`, `group_invites` -
`group_preferences`, `group_cart_items` (or unified cart item model) -
`group_checkout_snapshots`

Invariants: - Personal cart belongs to one user. - Group has one host. -
Group item has owner participant ID. - Guest mutation requires owner
match. - Host override is explicit and audited. - Locked cart cannot
mutate. - Checkout snapshot is immutable and versioned. - Confirmation
is bound to authenticated principal and snapshot.

## 6. Group state

``` mermaid
stateDiagram-v2
  [*] --> OPEN
  OPEN --> LOCKED: host starts review
  LOCKED --> OPEN: host reopens
  LOCKED --> CHECKOUT_PENDING: snapshot approved
  CHECKOUT_PENDING --> ORDER_PLACED: valid confirmation consumed
  OPEN --> EXPIRED: expiry
  LOCKED --> EXPIRED: expiry
```

Lock operation: transaction + row-level lock; transition `OPEN` to
`LOCKED`; increment version; create frozen snapshot. Every mutation
checks state in its own transaction.

## 7. Security

-   Bearer token resolves principal server-side.
-   MCP arguments do not accept authoritative `user_id`.
-   Invite token is cryptographically random, hashed at rest, expiring
    and revocable.
-   Enforce 15 participants and 30 active items server-side.
-   Display names length-limited, escaped for UI and treated as
    untrusted to LLM.
-   Restaurant descriptions/dish text untrusted.
-   No order without valid confirmation.
-   Never log bearer or invite secrets.

## 8. ETA

Dataset rule: ETA = prep minutes + travel time from restaurant
coordinates to user location. Use actual user coordinates when
available. Evaluation token only supplies city, so use documented
city-centre fallback coordinates and label ETA approximate. Document
average travel-speed assumption. Do not claim road-route precision
without routing data.

## 9. Order lifecycle

`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`.
Cancellation validates owner and allowed state. Use deterministic
background/polling simulator.

## 10. Deployment

Local: Next.js frontend, Commerce API, MCP server, PostgreSQL container,
agent using real MCP client. Production hosts must support Streamable
HTTP behaviour and streaming.

## 11. Observability

Log correlation ID, internal principal ID, MCP tool name,
duration/outcome, validation code, confirmation lifecycle and group
lock/permission events. Never log raw tokens or full sensitive
addresses.
