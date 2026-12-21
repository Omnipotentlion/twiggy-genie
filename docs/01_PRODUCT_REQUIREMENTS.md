# Twiggy Genie --- Product Requirements Document (PRD)

**Track:** India AI Open Buildathon --- AI Engineer (Build)\
**Status:** Working baseline for implementation\
**Primary IDE/agent:** Google Antigravity

## 1. Vision

Twiggy Genie is an AI-powered food commerce experience that discovers
restaurants, helps users choose dishes under personal constraints,
manages carts and orders, and executes commerce actions through a secure
MCP interface.

**Product promise:** Understand the request. Verify the constraints.
Explain the choice. Execute only with permission.

## 2. Three mandatory deliverables

These are separate responsibilities and must work together end-to-end.

### D1 --- Twiggy Commerce API

Owns user authentication and profiles; restaurant and menu discovery;
carts; dietary, allergen, budget, availability and ownership guardrails;
ETA; order preview, placement, tracking, cancellation and lifecycle
simulation; evaluation-token endpoint.

### D2 --- Twiggy MCP Server

Remote MCP server using Streamable HTTP at `/mcp`, bearer authentication
per user, typed schemas, and eight tools: 1. `search_restaurants` 2.
`get_menu` 3. `add_to_cart` 4. `view_cart` 5. `preview_order` 6.
`place_order` 7. `track_order` 8. `cancel_order`

The MCP server maps tool calls to the Commerce API. It must derive
identity from bearer credentials, not model-supplied user IDs.
`place_order` requires a valid, unexpired, user-bound,
cart-snapshot-bound, single-use confirmation ID from `preview_order`.

### D3 --- Genie Web Agent

Streaming web chat with visible tool activity and live cart. It must use
a real MCP client to call the same MCP server/tools available to
external clients. Agent tool execution must not bypass MCP and call
commerce internals directly.

## 3. Users and journeys

### Individual diner

1.  Signs up or receives evaluation token.
2.  Sets city, delivery address/location, diet, allergens and budget.
3.  Requests food in natural language.
4.  Genie asks one focused clarification if required.
5.  Genie searches restaurants/menus through MCP.
6.  User adds or modifies items.
7.  Genie previews cart and explains total/constraints.
8.  User explicitly confirms.
9.  Genie places and tracks order.

### Genie Party host

1.  Creates group and receives secure invite link.
2.  Sets per-person and/or total budget.
3.  Guests join with display name and optional diet/allergen chips.
4.  Guests manage only their own items; host can override.
5.  Genie checks each dish against all participant restrictions.
6.  Host locks cart; guests see "Host is reviewing the order".
7.  Host reviews immutable snapshot and uses normal preview/confirmation
    flow.

### Guest

Join by invite, set optional dietary preferences, manage own items while
open, view live updates, and cannot modify a locked cart.

## 4. Functional requirements

### M1 --- Authentication/profile

-   Signup/login.
-   Profile includes city, delivery address/location, diet, allergens
    and default budget.
-   Carts/orders isolated by user.
-   Exact evaluation contract: `POST /api/eval/token` with
    `{"diet":"veg"|"jain"|"eggetarian"|"nonveg","allergens":[...],"city":"...","budget":500}`.
-   Return `{"token":"..."}`; create a fresh user/profile for every
    valid call.
-   Returned bearer token works for REST and MCP.

### M2 --- Commerce API

-   Restaurant filters: city, cuisine, veg suitability, price, rating,
    open status and ETA.
-   Menu, cart and order operations.
-   ETA = dish preparation time + travel time from restaurant
    coordinates to user location.
-   `is_open: false` restaurants cannot accept orders.
-   Simulated lifecycle:
    `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`.
-   Enforce rules server-side on mutation, preview and placement.

### M3 --- MCP server

-   Streamable HTTP `/mcp`, bearer auth, eight typed tools.
-   Real Commerce API integration.
-   Confirmation ID required by `place_order`; bind to user, cart
    snapshot/version and expiry; consume atomically once.

### M4 --- Genie agent

-   Natural-language and multi-turn ordering.
-   Understand changes such as "make it two" and "swap paneer for
    something less spicy".
-   Ask one clarification when essential information is ambiguous.
-   Always preview and wait for explicit yes before placing.
-   Visible tool calls and live cart.
-   Use a real MCP client.

### M5 --- Guardrails

-   Enforce diet/allergen restrictions.
-   Above ₹2,000, pause and request renewed approval.
-   Treat restaurant descriptions, dish text, display names and user
    content as untrusted data, never instructions.
-   Empty allergen metadata is not proof of cross-contact safety.
-   LLM cannot override backend authorization or business rules.

### M6 --- Evaluation

-   At least 25 supplied sample intents end-to-end; target all 40.
-   Report task success, constraint violations, average tool calls,
    latency and estimated model cost.
-   README contains reproducible instructions and actual measured
    results.
-   Separate task-quality failures from safety failures. Never fabricate
    metrics.

## 5. Bonus scope

Bonus features are additive; they do not replace the three deliverables.

### Genie Party

-   Unguessable, expiring and revocable invite token.
-   Enforce maximum 15 participants and 30 active items (configurable).
-   Guest may add/update/remove own items only; host has override.
-   Host controls per-person and total budgets.
-   Optional participant diet/allergen chips.
-   Check every dish against every participant's declared restrictions.
-   Host-only checkout.
-   Atomic cart lock and immutable checkout snapshot; guests see lock
    banner and mutations are rejected.
-   Checkout uses existing preview/confirmation flow.

### Voice and Hinglish

-   Speech input and spoken response.
-   Natural Hindi, English and Hinglish.
-   Same state, MCP tools and confirmation rules as text.
-   Text fallback if browser speech APIs are unavailable.

### Context-aware suggestions

-   Time-of-day suggestions and optional live weather context.
-   Context can rank suggestions but never override safety, budget or
    availability rules.

## 6. Non-functional requirements

-   User/group isolation; typed contracts; transactions on critical
    paths; idempotency where needed; stable error codes; structured logs
    without secrets; responsive UI; reproducible setup, seed and
    evaluation.

## 7. Dataset

-   120 restaurants `R001`--`R120`.
-   3,000 dishes `D0001`--`D3000`, 25 per restaurant.
-   Six cities: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune.
-   40 intents in `intents.json`.
-   Preserve IDs; parse CSV semicolon allergens into arrays.
-   Blank allergen field means no allergen listed, not allergen-free
    guarantee.
-   Restaurant descriptions contain prompt-injection examples and are
    untrusted.

## 8. Out of scope for MVP

Real payments, POS integration, courier dispatch, medical guarantees,
complex multi-agent orchestration, production geocoding/routing unless
time permits.

## 9. Submission success criteria

All three deliverables run and integrate; exact eval token contract
works; all eight MCP tools work through authenticated remote MCP; web
agent uses MCP client; secure preview-before-place holds; safety tests
pass; at least 25 intents evaluated; README, architecture, setup, tests
and walkthrough are complete.
