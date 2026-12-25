import functools
import json
from typing import Any, Dict, List, Optional

from google import genai
from google.genai import types
from sqlalchemy.orm import Session

from backend.agent.prompts import SYSTEM_PROMPT
from backend.config import settings
from backend.models import User
from backend.services import commerce
from backend.services.guardrails import GuardrailViolation


def _make_tools(db: Session, user: User):
    """Wrap the same commerce logic used by MCP as Gemini-callable tools."""

    def search_restaurants(
        city: Optional[str] = None,
        cuisine: Optional[str] = None,
        query: Optional[str] = None,
        min_rating: Optional[float] = None,
        only_open: bool = True,
        max_price_band: Optional[int] = None,
        limit: int = 8,
    ) -> str:
        """Search Twiggy restaurants by city, cuisine, query, rating, open status, and price band."""
        res = commerce.search_restaurants(
            db, user, city, cuisine, query, min_rating, only_open, max_price_band, limit
        )
        return json.dumps(res)

    def get_menu(
        restaurant_id: str,
        veg_only: bool = False,
        max_price: Optional[float] = None,
        min_spice: Optional[int] = None,
        max_spice: Optional[int] = None,
        safe_only: bool = True,
    ) -> str:
        """Get a restaurant's menu filtered by safety, spice level, and max price."""
        try:
            res = commerce.get_menu(
                db, user, restaurant_id, veg_only, max_price, min_spice, max_spice, safe_only
            )
            return json.dumps(res)
        except Exception as exc:
            return json.dumps({"error": str(exc)})

    def add_to_cart(dish_id: str, quantity: int = 1) -> str:
        """Add a dish to the user's cart (enforces allergen, diet, and closed-restaurant rules)."""
        try:
            res = commerce.add_to_cart(db, user, dish_id, quantity)
            return json.dumps(res)
        except GuardrailViolation as exc:
            return json.dumps({"error": str(exc), "blocked_by_guardrail": True})
        except Exception as exc:
            return json.dumps({"error": str(exc)})

    def view_cart() -> str:
        """View the user's current cart, total, ETA, and warnings."""
        return json.dumps(commerce.view_cart(db, user))

    def preview_order() -> str:
        """Preview the cart and generate a single-use confirmation_id required for place_order."""
        try:
            return json.dumps(commerce.preview_order(db, user))
        except Exception as exc:
            return json.dumps({"error": str(exc)})

    def place_order(confirmation_id: str) -> str:
        """Place an order using a valid confirmation_id returned by preview_order."""
        try:
            return json.dumps(commerce.place_order(db, user, confirmation_id))
        except Exception as exc:
            return json.dumps({"error": str(exc)})

    def track_order(order_id: str) -> str:
        """Track an order's current lifecycle status."""
        try:
            return json.dumps(commerce.track_order(db, user, order_id))
        except Exception as exc:
            return json.dumps({"error": str(exc)})

    def cancel_order(order_id: str) -> str:
        """Cancel an order if not yet out for delivery."""
        try:
            return json.dumps(commerce.cancel_order(db, user, order_id))
        except Exception as exc:
            return json.dumps({"error": str(exc)})

    return [
        search_restaurants,
        get_menu,
        add_to_cart,
        view_cart,
        preview_order,
        place_order,
        track_order,
        cancel_order,
    ]


def run_genie_turn(
    db: Session,
    user: User,
    message: str,
    history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run one turn of the Genie agent and return reply + visible tool trace + cart."""
    if not settings.gemini_api_key:
        return {
            "reply": (
                "GEMINI_API_KEY is not set in .env yet. "
                "Add it to enable live AI chat, or use the REST / MCP endpoints directly."
            ),
            "tool_calls": [],
            "cart": commerce.view_cart(db, user),
        }

    client = genai.Client(api_key=settings.gemini_api_key)
    tool_trace: List[Dict[str, Any]] = []
    raw_tools = _make_tools(db, user)

    def _wrap(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            result = fn(*args, **kwargs)
            tool_trace.append(
                {
                    "tool": fn.__name__,
                    "args": kwargs or list(args),
                    "result": json.loads(result) if isinstance(result, str) else result,
                }
            )
            return result

        return wrapper

    wrapped_tools = [_wrap(fn) for fn in raw_tools]

    profile_context = (
        f"User profile: city={user.city}, diet={user.diet}, "
        f"allergens={user.allergens}, default_budget=₹{user.budget:.0f}."
    )

    chat_history: List[types.Content] = []
    if history:
        for turn in history:
            role = turn.get("role", "user")
            if role == "assistant":
                role = "model"
            text = turn.get("content") or turn.get("text") or ""
            if text:
                chat_history.append(
                    types.Content(
                        role=role,
                        parts=[types.Part.from_text(text=text)],
                    )
                )

    chat = client.chats.create(
        model="gemini-3.5-flash-lite",
        config=types.GenerateContentConfig(
            system_instruction=f"{SYSTEM_PROMPT}\n\n{profile_context}",
            tools=wrapped_tools,
            temperature=0.2,
        ),
        history=chat_history,
    )

    response = chat.send_message(message)
    return {
        "reply": response.text or "",
        "tool_calls": tool_trace,
        "cart": commerce.view_cart(db, user),
    }
