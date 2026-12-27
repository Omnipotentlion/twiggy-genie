"""FastAPI application entrypoint for Twiggy Genie Commerce API."""

from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.cart import router as cart_router
from app.api.catalog import router as catalog_router
from app.api.eval import router as eval_router
from app.api.orders import operator_router, router as orders_router
from app.api.profile import router as profile_router
from app.core.errors import register_exception_handlers

app = FastAPI(
    title="Twiggy Genie Commerce API",
    version="0.8.0-sprint",
    description="Catalog, authentication, profile, cart, and order lifecycle API for Twiggy Genie.",
)

register_exception_handlers(app)

app.include_router(catalog_router)
app.include_router(auth_router)
app.include_router(eval_router)
app.include_router(profile_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(operator_router)
