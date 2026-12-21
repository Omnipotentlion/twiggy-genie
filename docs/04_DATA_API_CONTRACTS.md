# Data & API Contracts

**Status:** Proposed implementation contract. Exact evaluation-token and
MCP requirements are mandatory; other REST paths are proposed.

## 1. Dataset

### Restaurants

`restaurants.csv` / `restaurants.json`: 120 records. Fields: `id`
(`R001`--`R120`), `name`, `city`, `cuisine`, `description`, `lat`,
`lng`, `rating`, `open_hours`, `is_open`, `price_band` (1--4).

### Dishes

`dishes.csv` / `dishes.json`: 3,000 records, 25 per restaurant. Fields:
`id` (`D0001`--`D3000`), `restaurant_id`, `name`, `veg_type`
(`veg|egg|nonveg`), `jain_friendly`, `spice_level`, `allergens`, `price`
(INR), `prep_minutes`, `rating`.

Allergen labels include `dairy`, `egg`, `gluten`, `peanut`, `shellfish`,
`soy`, `tree_nut`. CSV allergen values are semicolon-separated. Blank
means no allergen listed, not proof of safety. Preserve IDs and validate
foreign keys.

### Intents

`intents.json` contains 40 sample requests with profile, text and
expected behaviour. Evaluate at least 25; target all 40.

## 2. Authentication

### Exact evaluation-token contract

`POST /api/eval/token`

Request:

``` json
{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Bengaluru",
  "budget": 500
}
```

Allowed diet values: `veg`, `jain`, `eggetarian`, `nonveg`.

Response:

``` json
{"token": "<bearer-token>"}
```

Create a fresh user/profile on each valid request. Returned bearer works
with REST and MCP. Principal comes from token, not user ID in tool
arguments.

Proposed normal auth routes: `POST /api/auth/signup`,
`POST /api/auth/login`, `GET /api/me`, `PATCH /api/me`.

## 3. Proposed REST routes

### Restaurants/menus

-   `GET /api/restaurants?city=&cuisine=&diet=&max_price=&min_rating=&open_only=&max_eta=`
-   `GET /api/restaurants/{restaurant_id}`
-   `GET /api/restaurants/{restaurant_id}/menu`

### Personal cart

-   `GET /api/cart`
-   `POST /api/cart/items`
-   `PATCH /api/cart/items/{item_id}`
-   `DELETE /api/cart/items/{item_id}`

### Orders

-   `POST /api/orders/preview`
-   `POST /api/orders`
-   `GET /api/orders/{order_id}`
-   `POST /api/orders/{order_id}/cancel`

### Groups (bonus)

-   `POST /api/groups`
-   `POST /api/groups/join`
-   `GET /api/groups/{group_id}`
-   `POST /api/groups/{group_id}/items`
-   `PATCH /api/groups/{group_id}/items/{item_id}`
-   `DELETE /api/groups/{group_id}/items/{item_id}`
-   `PATCH /api/groups/{group_id}/budgets`
-   `POST /api/groups/{group_id}/lock`
-   `POST /api/groups/{group_id}/unlock`
-   `POST /api/groups/{group_id}/checkout`

## 4. MCP

Endpoint `/mcp`; Streamable HTTP; bearer auth per user.

Required tools: - `search_restaurants`: city and optional cuisine, diet,
max price, minimum rating, open-only and ETA filters; use profile
defaults if omitted. - `get_menu`: restaurant ID and optional
filters/pagination. - `add_to_cart`: dish ID and quantity; validate
restaurant availability, diet, allergens and quantity. - `view_cart`:
authenticated user's cart only. - `preview_order`: return summary,
validations, total and opaque confirmation ID when eligible. -
`place_order`: confirmation ID required; reject missing, expired,
reused, cross-user or stale confirmation. - `track_order`: verify order
ownership. - `cancel_order`: verify ownership and lifecycle state.

## 5. Error shape

``` json
{
  "error": {
    "code": "CART_LOCKED",
    "message": "The shared cart is locked while the host reviews the order.",
    "details": {}
  }
}
```

Suggested codes: `AUTH_REQUIRED`, `FORBIDDEN`, `NOT_FOUND`,
`VALIDATION_ERROR`, `RESTAURANT_CLOSED`, `DIET_CONFLICT`,
`ALLERGEN_CONFLICT`, `BUDGET_CONFIRMATION_REQUIRED`,
`CONFIRMATION_REQUIRED`, `CONFIRMATION_EXPIRED`,
`CONFIRMATION_REPLAYED`, `CART_CHANGED`, `CART_LOCKED`,
`GROUP_LIMIT_REACHED`, `ITEM_LIMIT_REACHED`.

## 6. Diet and allergen policy

-   `veg`: `veg_type == "veg"`.
-   `jain`: veg and `jain_friendly == true`.
-   `eggetarian`: veg or egg.
-   `nonveg`: any supplied veg type.
-   All diets remain subject to allergen conflicts.
-   Recheck add/update, preview and place.
-   Group: check each selected dish against every participant's declared
    restrictions and identify affected participant.
-   Host override cannot bypass hard allergen/diet policy.

## 7. Budget

-   Profile has default budget.
-   Server calculates cart total.
-   Above ₹2,000, pause and request renewed explicit approval.
-   Group supports per-person and total host-set caps.
-   Do not invent delivery fees; document any fee if implemented.
-   INR integer prices.

## 8. Confirmation lifecycle

Example preview:

``` json
{
  "cart_version": 12,
  "total": 480,
  "warnings": [],
  "confirmation_id": "<opaque-random-id>",
  "expires_at": "2026-12-21T18:30:00Z"
}
```

Confirmation must be cryptographically random, bound to user and exact
cart version/snapshot, short-lived, single-use, invalidated by cart
mutation and consumed atomically.

## 9. Group contract

Roles: `HOST`, `GUEST`. States: `OPEN`, `LOCKED`, `CHECKOUT_PENDING`,
`ORDER_PLACED`, `EXPIRED`.

Guest may add/update/remove own items only. Host may manage any item,
budgets, lock/unlock and checkout. Every check is server-side.

Limits: maximum 15 participants (recommended count includes host) and 30
active items. Invite token is high entropy, hashed, expiring and
revocable. Display name is length-limited and safe for rendering, but
still untrusted to LLM.

Lock is transactional, increments cart version and creates immutable
snapshot. Mutations fail while locked. Checkout uses snapshot and normal
confirmation flow.

## 10. ETA

ETA minutes = prep minutes + estimated travel time. Use user coordinates
where available. For city-only evaluation profiles, use documented
city-centre fallback and label approximate. Document travel-speed
assumption; no claim of road-route precision without routing data.
