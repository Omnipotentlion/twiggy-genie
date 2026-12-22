"""FastAPI application entrypoint for Twiggy Genie Commerce API."""

from fastapi import FastAPI

from app.api.catalog import router as catalog_router

app = FastAPI(
    title="Twiggy Genie Commerce API",
    version="0.2.0-m1.2",
    description="Read-only catalog REST API for Twiggy Genie (M1.2).",
)

app.include_router(catalog_router)
