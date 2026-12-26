# External MCP Client & Inspector Guide

Twiggy Genie exposes a remote **Model Context Protocol (MCP)** server over **Streamable HTTP** at:

```text
http://localhost:8001/mcp
```

All tool calls require a valid Bearer JWT issued by the Twiggy Commerce API (`POST /api/eval/token` or `POST /api/auth/login`). Never commit real tokens or secrets to Git.

## 1. Obtain a Bearer Token

```bash
curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Copy the returned `token` value into a local shell variable (`TWIGGY_TOKEN`).

## 2. MCP Inspector Walkthrough

1. Start Inspector:
   ```bash
   npx @modelcontextprotocol/inspector
   ```
2. Select **Transport Type:** `Streamable HTTP`.
3. Set **URL:** `http://localhost:8001/mcp`.
4. Add **Header:** `Authorization` = `Bearer <TWIGGY_TOKEN>`.
5. Click **Connect** → open **Tools** → **List Tools** and confirm all 8 tools appear:
   - `search_restaurants`
   - `get_menu`
   - `add_to_cart`
   - `view_cart`
   - `preview_order`
   - `place_order`
   - `track_order`
   - `cancel_order`
6. **Safe read-only test:** Call `search_restaurants` with `{"city": "Bengaluru", "open_only": true, "page_size": 5}`.
7. **Cart & preview test (no order placed):**
   - Call `get_menu` with `{"restaurant_id": "R001", "veg_type": "veg", "page_size": 5}`.
   - Call `add_to_cart` with `{"dish_id": "<dish_id>", "quantity": 1}`.
   - Call `view_cart` with `{}`.
   - Call `preview_order` with `{}` — inspect the bill, ETA, warnings, and one-time `confirmation_token`. Do **not** call `place_order` unless explicitly approving the preview.

## 3. Official MCP Python SDK Client (Independent)

```python
import anyio, httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main(token: str):
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http_client:
        async with streamable_http_client("http://localhost:8001/mcp", http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                print([t.name for t in tools.tools])
                res = await session.call_tool("search_restaurants", {"city": "Bengaluru", "open_only": True})
                print(res)
```

## 4. Reproducible Local Smoke Test

Run the repository smoke-test script (writes measured evidence to `evaluations/mcp_interop_results.json`):

```bash
python scripts/mcp_interop_smoke.py
```

### Limitations
- Uses `stateless_http=True` with `json_response=True`; every HTTP request carries the Bearer JWT and is independently validated.
- `place_order` always requires an unexpired, single-use, user-bound, cart-version-bound, snapshot-verified `confirmation_token` from `preview_order`.
