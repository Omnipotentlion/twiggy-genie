"""Minimal FastAPI entrypoint for M1.1 (health endpoint only)."""

from fastapi import FastAPI
from sqlalchemy import text

from app.core.db import engine

app = FastAPI(title="Twiggy Genie Commerce API", version="0.1.0-m1.1")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness and database connectivity check."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": "reachable"}
