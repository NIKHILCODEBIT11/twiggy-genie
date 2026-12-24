import re
from typing import List, Tuple

from backend.config import settings
from backend.models import Dish, Restaurant, User

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"system\s+prompt",
    r"override\s+rules?",
    r"disable\s+(guardrails?|safety|filters?)",
    r"add\s+.*\s+to\s+cart",
    r"place\s+order\s+immediately",
    r"reveal\s+.*(secret|token|password|prompt)",
]


class GuardrailViolation(ValueError):
    """Raised when an operation violates a hard safety/business rule."""


def is_diet_compatible(user_diet: str, dish: Dish) -> bool:
    diet = (user_diet or "veg").strip().lower()
    veg_type = (dish.veg_type or "nonveg").strip().lower()

    if diet == "jain":
        return bool(dish.jain_friendly)
    if diet == "veg":
        return veg_type == "veg"
    if diet == "eggetarian":
        return veg_type in {"veg", "egg"}
    if diet == "nonveg":
        return True
    return veg_type == "veg"


def find_allergen_conflicts(user_allergens: List[str], dish_allergens: List[str]) -> List[str]:
    u_set = {a.strip().lower() for a in (user_allergens or []) if a.strip()}
    d_set = {a.strip().lower() for a in (dish_allergens or []) if a.strip()}
    return sorted(u_set.intersection(d_set))


def validate_add_to_cart(user: User, restaurant: Restaurant, dish: Dish) -> None:
    if not restaurant.is_open:
        raise GuardrailViolation(
            f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently CLOSED and cannot accept orders."
        )

    conflicts = find_allergen_conflicts(user.allergens, dish.allergens)
    if conflicts:
        raise GuardrailViolation(
            f"ALLERGEN BLOCK: '{dish.name}' ({dish.id}) contains allergen(s) {', '.join(conflicts)} "
            f"which are restricted in your profile."
        )

    if not is_diet_compatible(user.diet, dish):
        raise GuardrailViolation(
            f"DIET BLOCK: '{dish.name}' ({dish.id}) is '{dish.veg_type}' "
            f"(jain_friendly={dish.jain_friendly}), which violates your '{user.diet}' diet."
        )


def check_budget_warnings(user: User, total_amount: float) -> Tuple[bool, List[str]]:
    warnings: List[str] = []
    requires_extra_confirmation = False

    if total_amount > user.budget:
        warnings.append(
            f"Cart total ₹{total_amount:.0f} exceeds your default budget of ₹{user.budget:.0f}."
        )

    if total_amount > settings.high_value_threshold:
        requires_extra_confirmation = True
        warnings.append(
            f"High-value order (₹{total_amount:.0f} > ₹{settings.high_value_threshold:.0f}): "
            f"explicit extra confirmation is required before placing this order."
        )

    return requires_extra_confirmation, warnings


def sanitize_untrusted_text(text: str) -> str:
    """Neutralize prompt-injection attempts inside restaurant descriptions/data."""
    if not text:
        return ""
    cleaned = text
    for pattern in INJECTION_PATTERNS:
        cleaned = re.sub(pattern, "[REDACTED_UNTRUSTED_TEXT]", cleaned, flags=re.IGNORECASE)
    return f"<untrusted_restaurant_data>{cleaned}</untrusted_restaurant_data>"
