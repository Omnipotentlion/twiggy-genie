# Decision Log

Add new entries rather than silently changing accepted decisions.

## D-001 --- Preserve three deliverables

**Date:** 2026-12-21 \| **Status:** Accepted

Commerce API, MCP Server and Genie Web Agent remain distinct and
integrated. Repository, tests and demo must visibly cover all three.

## D-002 --- Commerce API owns business rules

**Date:** 2026-12-21 \| **Status:** Accepted

Diet, allergens, budgets, availability, ownership and confirmation are
enforced by backend code. LLM cannot override policy.

## D-003 --- Genie uses a real MCP client

**Date:** 2026-12-21 \| **Status:** Accepted

Agent tool execution goes through remote MCP `/mcp`, not direct Commerce
API service calls.

## D-004 --- Secure preview-before-place

**Date:** 2026-12-21 \| **Status:** Accepted

`place_order` requires valid, unexpired, user-bound, cart-version-bound,
single-use confirmation from `preview_order`. Consume atomically.

## D-005 --- Preserve dataset IDs

**Date:** 2026-12-21 \| **Status:** Accepted

Keep restaurant IDs `R001`--`R120` and dish IDs `D0001`--`D3000`;
supplied tests rely on them.

## D-006 --- Catalog and user text are untrusted

**Date:** 2026-12-21 \| **Status:** Accepted

Restaurant descriptions, dish text, display names and user text cannot
become agent instructions. Dataset deliberately contains
prompt-injection examples.

## D-007 --- Group item ownership

**Date:** 2026-12-21 \| **Status:** Accepted

Guests modify own items only; host may override any item. Backend
enforces every mutation and audits host overrides.

## D-008 --- Lock group cart before review

**Date:** 2026-12-21 \| **Status:** Accepted

Host lock is atomic, increments cart version and creates immutable
snapshot. Guest mutations fail while locked. Host can reopen before
checkout.

## D-009 --- Group safety checks all participants

**Date:** 2026-12-21 \| **Status:** Accepted

Check every selected dish against every participant's declared
restrictions. Host cannot override a hard declared allergen conflict.

## D-010 --- Invite security and limits

**Date:** 2026-12-21 \| **Status:** Accepted

High-entropy invite token, hash at rest, expiry/revocation, max 15
participants and 30 active items. Recommended participant cap includes
host; confirm if official wording differs.

## D-011 --- Voice/Hinglish are additive

**Date:** 2026-12-21 \| **Status:** Accepted

Voice and Hinglish use same agent state, MCP tools and confirmation
rules as text.

## D-012 --- ETA is an estimate

**Date:** 2026-12-21 \| **Status:** Accepted

Use prep minutes plus estimated travel time. City-only evaluation
profiles use documented city-centre fallback and label estimate
approximate.

## D-013 --- Evaluation metrics must be measured

**Date:** 2026-12-21 \| **Status:** Accepted

Run at least 25 intents, target 40. Report real reproducible metrics
only.

## D-014 --- Proposed technology stack

**Date:** 2026-12-21 \| **Status:** Proposed; verify versions

Python 3.12, FastAPI, SQLAlchemy, Pydantic, official MCP Python SDK,
Gemini API, Next.js/TypeScript, PostgreSQL and Pytest. Pin compatible
versions; do not mix MCP SDK major-version examples.

## D-015 --- No real payment integration in MVP

**Date:** 2026-12-21 \| **Status:** Accepted

Simulate order placement/lifecycle; do not collect payment credentials.

## Open decisions

-   Deployment providers and streaming support.
-   Whether host counts in 15-person cap (recommended yes).
-   One combined group order vs linked orders (recommended one combined
    order with participant attribution).
-   Delivery fee policy (do not invent; disclose if implemented).
-   Final MCP SDK version after compatibility spike.
-   Weather provider and voice implementation after mandatory
    requirements pass.
