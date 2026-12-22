"""FastAPI application entrypoint for Twiggy Genie Commerce API."""

from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.catalog import router as catalog_router

app = FastAPI(
    title="Twiggy Genie Commerce API",
    version="0.3.0-s2.2",
    description="Catalog and authentication REST API for Twiggy Genie.",
)

app.include_router(catalog_router)
app.include_router(auth_router)
