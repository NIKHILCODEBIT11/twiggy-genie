import contextvars
from typing import Any, Dict, List, Optional

from mcp.server.fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from backend.auth import get_user_from_token
from backend.database import SessionLocal
from backend.services import commerce
from backend.services.guardrails import GuardrailViolation

# Per-request bearer token stored safely in ContextVar for async MCP calls
current_user_token: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "current_user_token", default=None
)

mcp = FastMCP(
    "Twiggy Genie",
    stateless_http=True,
)


def _get_authed_context():
    token = current_user_token.get()
    if not token:
        raise ValueError("Unauthorized: missing Authorization Bearer token.")
    db = SessionLocal()
    try:
        user = get_user_from_token(token, db)
        return db, user
    except Exception:
        db.close()
        raise


@mcp.tool()
def search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    only_open: bool = True,
    max_price_band: Optional[int] = None,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Search Twiggy restaurants by city, cuisine, name query, rating, open status, and price band."""
    db, user = _get_authed_context()
    try:
        return commerce.search_restaurants(
            db=db,
            user=user,
            city=city,
            cuisine=cuisine,
            query=query,
            min_rating=min_rating,
            only_open=only_open,
            max_price_band=max_price_band,
            limit=limit,
        )
    finally:
        db.close()


@mcp.tool()
def get_menu(
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[float] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    safe_only: bool = True,
) -> Dict[str, Any]:
    """Get a restaurant's menu filtered by dietary safety, allergens, spice level, and price."""
    db, user = _get_authed_context()
    try:
        return commerce.get_menu(
            db=db,
            user=user,
            restaurant_id=restaurant_id,
            veg_only=veg_only,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
            safe_only=safe_only,
        )
    finally:
        db.close()


@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> Dict[str, Any]:
    """Add a dish to the authenticated user's cart. Enforces allergen, diet, and closed-restaurant rules."""
    db, user = _get_authed_context()
    try:
        return commerce.add_to_cart(db=db, user=user, dish_id=dish_id, quantity=quantity)
    except GuardrailViolation as exc:
        return {"error": str(exc), "blocked_by_guardrail": True}
    finally:
        db.close()


@mcp.tool()
def view_cart() -> Dict[str, Any]:
    """View the authenticated user's current cart, total amount, ETA, and budget warnings."""
    db, user = _get_authed_context()
    try:
        return commerce.view_cart(db=db, user=user)
    finally:
        db.close()


@mcp.tool()
def preview_order() -> Dict[str, Any]:
    """Preview the current cart and generate a single-use, expiring confirmation_id required for place_order."""
    db, user = _get_authed_context()
    try:
        return commerce.preview_order(db=db, user=user)
    except GuardrailViolation as exc:
        return {"error": str(exc), "blocked_by_guardrail": True}
    finally:
        db.close()


@mcp.tool()
def place_order(confirmation_id: str) -> Dict[str, Any]:
    """Place an order using a valid, unexpired confirmation_id returned by preview_order."""
    db, user = _get_authed_context()
    try:
        return commerce.place_order(db=db, user=user, confirmation_id=confirmation_id)
    except GuardrailViolation as exc:
        return {"error": str(exc), "blocked_by_guardrail": True}
    finally:
        db.close()


@mcp.tool()
def track_order(order_id: str) -> Dict[str, Any]:
    """Track an order's current lifecycle status (PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED)."""
    db, user = _get_authed_context()
    try:
        return commerce.track_order(db=db, user=user, order_id=order_id)
    finally:
        db.close()


@mcp.tool()
def cancel_order(order_id: str) -> Dict[str, Any]:
    """Cancel an order if it has not yet gone out for delivery."""
    db, user = _get_authed_context()
    try:
        return commerce.cancel_order(db=db, user=user, order_id=order_id)
    except GuardrailViolation as exc:
        return {"error": str(exc), "blocked_by_guardrail": True}
    finally:
        db.close()


class MCPAuthMiddleware(BaseHTTPMiddleware):
    """Extracts Bearer token for /mcp requests and rejects unauthenticated calls."""

    async def dispatch(self, request: Request, call_next):
        if request.url.path.startswith("/mcp"):
            auth_header = request.headers.get("authorization", "")
            if not auth_header.lower().startswith("bearer "):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Missing or invalid Authorization Bearer token for /mcp"},
                )
            token = auth_header.split(" ", 1)[1].strip()
            # Validate token upfront
            db = SessionLocal()
            try:
                get_user_from_token(token, db)
            except Exception as exc:
                return JSONResponse(status_code=401, content={"detail": str(exc)})
            finally:
                db.close()

            ctx_token = current_user_token.set(token)
            try:
                return await call_next(request)
            finally:
                current_user_token.reset(ctx_token)

        return await call_next(request)


mcp_app = mcp.streamable_http_app()
