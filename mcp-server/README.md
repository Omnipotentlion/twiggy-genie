# Twiggy Genie — Remote MCP Server (`mcp-server/`)

Authenticated remote **Model Context Protocol (MCP)** server over **Streamable HTTP** at `/mcp`, built with the official MCP Python SDK (`mcp==2.4.1`).

## Architecture

- Exposes `POST /mcp` (Streamable HTTP, `stateless_http=True`, `json_response=True`) and `GET /health`.
- Validates the same HS256 Bearer JWT issued by `commerce-api` on **every** HTTP request via `BearerAuthMiddleware`.
- Never connects directly to PostgreSQL and never duplicates business rules.
- Forwards the caller's original `Authorization: Bearer <token>` header to `COMMERCE_API_BASE_URL` for every tool call.

## Required Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `JWT_SECRET_KEY` | dev placeholder | Must match Commerce API signing secret (`>=32` bytes in production) |
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm |
| `COMMERCE_API_BASE_URL` | `http://localhost:8000` | Base URL of the Twiggy Commerce API |
| `COMMERCE_API_TIMEOUT_SECONDS` | `15.0` | Upstream HTTP timeout |
| `MCP_HOST` | `0.0.0.0` | Bind host |
| `MCP_PORT` | `8001` | Bind port |
| `MCP_PATH` | `/mcp` | Streamable HTTP endpoint path |

## Eight MCP Tools

| Tool | Type | Commerce API Mapping |
|---|---|---|
| `search_restaurants` | Read-only | `GET /api/restaurants` |
| `get_menu` | Read-only | `GET /api/restaurants/{id}` + `GET /api/restaurants/{id}/dishes` |
| `add_to_cart` | Mutating | `POST /api/cart/items` |
| `view_cart` | Read-only | `GET /api/cart` |
| `preview_order` | Mutating (preview snapshot only) | `POST /api/orders/preview` |
| `place_order` | Mutating | `POST /api/orders` |
| `track_order` | Read-only | `GET /api/orders/{order_id}` |
| `cancel_order` | Mutating | `POST /api/orders/{order_id}/cancel` |

## Local Startup

```bash
cd mcp-server
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

## Connecting an MCP Client

Connect any Streamable HTTP MCP client to `http://localhost:8001/mcp` with header:

```text
Authorization: Bearer <token-from-login-or-eval-token>
```

## Running Tests

```bash
python -m pytest mcp-server/tests -v
```
