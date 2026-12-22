"""FastAPI application entrypoint for Twiggy Genie Commerce API."""

from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.catalog import router as catalog_router
from app.api.eval import router as eval_router

app = FastAPI(
    title="Twiggy Genie Commerce API",
    version="0.4.0-s2.3",
    description="Catalog, authentication, and evaluation token REST API for Twiggy Genie.",
)

app.include_router(catalog_router)
app.include_router(auth_router)
app.include_router(eval_router)
