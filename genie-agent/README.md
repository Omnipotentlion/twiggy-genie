# Twiggy Genie — Agent Backend (`genie-agent/`)

Gemini-powered FastAPI orchestrator connecting to the existing remote MCP server (`/mcp`) via the **official MCP Python SDK** (`mcp==2.4.1`, Streamable HTTP).

## Architecture

`Browser (Next.js) → genie-agent (:8002) → Official MCP Client → mcp-server (:8001/mcp) → commerce-api (:8000) → PostgreSQL`

- Never connects directly to PostgreSQL or imports `commerce-api` internals.
- `GEMINI_API_KEY` stays strictly on the server.
- Holds one-time `confirmation_token` strictly server-side bound to `(user_id, session_id, preview_id)`.
- Blocks Gemini from calling `place_order` from free-form chat ("okay"/"sure"); only `POST /api/agent/confirm-order` invokes `place_order` via MCP.

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `JWT_SECRET_KEY` | dev placeholder | Must match Commerce API & MCP server (`>=32` bytes in production) |
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm |
| `MCP_SERVER_URL` | `http://localhost:8001/mcp` | Remote MCP Streamable HTTP endpoint |
| `COMMERCE_API_BASE_URL` | `http://localhost:8000` | Used only for `/api/eval/token` bootstrap |
| `GEMINI_API_KEY` | `""` | Server-side Gemini API key (never exposed to browser) |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Configurable Gemini model name |
| `AGENT_MAX_TOOL_rounds` | `5` | Maximum bounded tool-calling rounds per chat turn |
| `SESSION_TTL_SECONDS` | `3600` | Conversation session expiry |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Allowed frontend origins |

## Local Startup

```bash
cd genie-agent
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8002
```

## Tests

```bash
python -m pytest genie-agent/tests -v
```
