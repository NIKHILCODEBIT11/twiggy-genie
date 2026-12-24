import datetime
import hashlib
import json
import math
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.config import settings
from backend.models import CartItem, Dish, Order, OrderConfirmation, Restaurant, User
from backend.services.guardrails import (
    GuardrailViolation,
    check_budget_warnings,
    find_allergen_conflicts,
    is_diet_compatible,
    sanitize_untrusted_text,
    validate_add_to_cart,
)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def estimate_eta_minutes(user: User, restaurant: Restaurant, prep_minutes: int = 15) -> int:
    dist_km = haversine_km(user.lat, user.lng, restaurant.lat, restaurant.lng)
    travel_minutes = max(5, round(dist_km * 3.5))
    return int(prep_minutes + travel_minutes)


def _compute_cart_hash(items: List[Dict[str, Any]]) -> str:
    canonical = json.dumps(
        sorted(items, key=lambda x: x["dish_id"]),
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def search_restaurants(
    db: Session,
    user: User,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    only_open: bool = True,
    max_price_band: Optional[int] = None,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    q = db.query(Restaurant)
    target_city = city or user.city
    if target_city:
        q = q.filter(Restaurant.city.ilike(f"%{target_city.strip()}%"))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if query:
        like = f"%{query.strip()}%"
        q = q.filter((Restaurant.name.ilike(like)) | (Restaurant.cuisine.ilike(like)))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)
    if only_open:
        q = q.filter(Restaurant.is_open.is_(True))
    if max_price_band is not None:
        q = q.filter(Restaurant.price_band <= max_price_band)

    results = []
    for r in q.order_by(Restaurant.rating.desc()).limit(limit).all():
        eta = estimate_eta_minutes(user, r, prep_minutes=15)
        results.append(
            {
                "id": r.id,
                "name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "description": sanitize_untrusted_text(r.description),
                "rating": r.rating,
                "open_hours": r.open_hours,
                "is_open": r.is_open,
                "price_band": r.price_band,
                "estimated_eta_minutes": eta,
            }
        )
    return results


def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[float] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    safe_only: bool = True,
) -> Dict[str, Any]:
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise ValueError(f"Restaurant '{restaurant_id}' not found.")

    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant_id).all()
    items = []
    for d in dishes:
        if veg_only and d.veg_type != "veg":
            continue
        if max_price is not None and d.price > max_price:
            continue
        if min_spice is not None and d.spice_level < min_spice:
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue

        conflicts = find_allergen_conflicts(user.allergens, d.allergens)
        diet_ok = is_diet_compatible(user.diet, d)
        if safe_only and (conflicts or not diet_ok):
            continue

        items.append(
            {
                "id": d.id,
                "restaurant_id": d.restaurant_id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": d.allergens,
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "eta_minutes": estimate_eta_minutes(user, restaurant, d.prep_minutes),
                "rating": d.rating,
                "diet_compatible": diet_ok,
                "allergen_conflicts": conflicts,
            }
        )

    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "description": sanitize_untrusted_text(restaurant.description),
            "is_open": restaurant.is_open,
            "rating": restaurant.rating,
        },
        "dishes": items,
    }


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1) -> Dict[str, Any]:
    if quantity <= 0:
        raise ValueError("Quantity must be at least 1.")

    dish = db.get(Dish, dish_id)
    if not dish:
        raise ValueError(f"Dish '{dish_id}' not found.")

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if not restaurant:
        raise ValueError(f"Restaurant '{dish.restaurant_id}' not found.")

    # Hard code-level guardrails
    validate_add_to_cart(user, restaurant, dish)

    # Clear cart if switching restaurants (single-restaurant order rule)
    existing_items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    if existing_items and existing_items[0].restaurant_id != restaurant.id:
        for ei in existing_items:
            db.delete(ei)
        db.commit()

    existing = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish.id)
        .first()
    )
    if existing:
        existing.quantity += quantity
    else:
        db.add(
            CartItem(
                user_id=user.id,
                restaurant_id=restaurant.id,
                dish_id=dish.id,
                quantity=quantity,
            )
        )
    db.commit()
    return view_cart(db, user)


def view_cart(db: Session, user: User) -> Dict[str, Any]:
    rows = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    items = []
    total = 0.0
    max_prep = 15
    restaurant_info = None

    for row in rows:
        dish = row.dish
        restaurant = row.restaurant
        line_total = float(dish.price) * row.quantity
        total += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        restaurant_info = {
            "id": restaurant.id,
            "name": restaurant.name,
            "is_open": restaurant.is_open,
        }
        items.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "quantity": row.quantity,
                "unit_price": dish.price,
                "line_total": line_total,
                "veg_type": dish.veg_type,
                "allergens": dish.allergens,
            }
        )

    eta = (
        estimate_eta_minutes(user, rows[0].restaurant, max_prep)
        if rows
        else 0
    )
    requires_extra, warnings = check_budget_warnings(user, total)
    return {
        "restaurant": restaurant_info,
        "items": items,
        "total_amount": round(total, 2),
        "estimated_eta_minutes": eta,
        "requires_extra_confirmation": requires_extra,
        "warnings": warnings,
    }


def preview_order(db: Session, user: User) -> Dict[str, Any]:
    cart = view_cart(db, user)
    if not cart["items"]:
        raise ValueError("Your cart is empty. Add items before previewing an order.")

    restaurant = db.get(Restaurant, cart["restaurant"]["id"])
    if not restaurant or not restaurant.is_open:
        raise GuardrailViolation("Cannot preview order: restaurant is currently closed.")

    confirmation_id = f"conf_{uuid.uuid4().hex[:16]}"
    expires_at = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        seconds=settings.confirmation_ttl_seconds
    )
    cart_hash = _compute_cart_hash(cart["items"])

    conf = OrderConfirmation(
        id=confirmation_id,
        user_id=user.id,
        cart_snapshot_json=json.dumps(cart),
        cart_hash=cart_hash,
        total_amount=cart["total_amount"],
        requires_extra_confirmation=cart["requires_extra_confirmation"],
        used=False,
        expires_at=expires_at,
    )
    db.add(conf)
    db.commit()

    return {
        "confirmation_id": confirmation_id,
        "expires_at": expires_at.isoformat(),
        "cart": cart,
        "message": (
            "Please confirm with this confirmation_id to place the order. "
            + (
                "Extra confirmation required because total exceeds ₹2,000."
                if cart["requires_extra_confirmation"]
                else ""
            )
        ).strip(),
    }


def place_order(db: Session, user: User, confirmation_id: str) -> Dict[str, Any]:
    if not confirmation_id:
        raise GuardrailViolation("confirmation_id is required to place an order.")

    conf = db.get(OrderConfirmation, confirmation_id)
    if not conf or conf.user_id != user.id:
        raise GuardrailViolation("Invalid confirmation_id for this user.")

    if conf.used:
        raise GuardrailViolation("This confirmation_id has already been used.")

    now = datetime.datetime.now(datetime.timezone.utc)
    expires_at = conf.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=datetime.timezone.utc)
    if now > expires_at:
        raise GuardrailViolation("confirmation_id has expired. Call preview_order again.")

    cart = view_cart(db, user)
    if not cart["items"]:
        raise GuardrailViolation("Cart is empty.")

    current_hash = _compute_cart_hash(cart["items"])
    if current_hash != conf.cart_hash:
        raise GuardrailViolation("Cart changed after preview_order. Please call preview_order again.")

    restaurant = db.get(Restaurant, cart["restaurant"]["id"])
    if not restaurant or not restaurant.is_open:
        raise GuardrailViolation("Restaurant is closed and cannot accept orders.")

    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        items_json=json.dumps(cart["items"]),
        total_amount=cart["total_amount"],
        delivery_eta_minutes=cart["estimated_eta_minutes"],
        status="PLACED",
    )
    conf.used = True
    db.add(order)

    # Clear user's cart
    for ci in db.query(CartItem).filter(CartItem.user_id == user.id).all():
        db.delete(ci)
    db.commit()
    db.refresh(order)

    return {
        "order_id": order.id,
        "status": order.status,
        "total_amount": order.total_amount,
        "delivery_eta_minutes": order.delivery_eta_minutes,
        "items": cart["items"],
    }


def _simulate_order_status(order: Order) -> str:
    if order.status == "CANCELLED":
        return "CANCELLED"
    now = datetime.datetime.now(datetime.timezone.utc)
    created = order.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=datetime.timezone.utc)
    elapsed = (now - created).total_seconds()

    if elapsed < 15:
        return "PLACED"
    if elapsed < 35:
        return "ACCEPTED"
    if elapsed < 60:
        return "PREPARING"
    if elapsed < 90:
        return "OUT_FOR_DELIVERY"
    return "DELIVERED"


def track_order(db: Session, user: User, order_id: str) -> Dict[str, Any]:
    order = db.get(Order, order_id)
    if not order or order.user_id != user.id:
        raise ValueError(f"Order '{order_id}' not found.")

    current_status = _simulate_order_status(order)
    if current_status != order.status:
        order.status = current_status
        db.commit()

    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "status": order.status,
        "total_amount": order.total_amount,
        "delivery_eta_minutes": order.delivery_eta_minutes,
        "items": json.loads(order.items_json),
    }


def cancel_order(db: Session, user: User, order_id: str) -> Dict[str, Any]:
    order = db.get(Order, order_id)
    if not order or order.user_id != user.id:
        raise ValueError(f"Order '{order_id}' not found.")

    current_status = _simulate_order_status(order)
    if current_status in {"OUT_FOR_DELIVERY", "DELIVERED"}:
        raise GuardrailViolation(f"Cannot cancel order in '{current_status}' status.")

    order.status = "CANCELLED"
    db.commit()
    return {"order_id": order.id, "status": order.status, "message": "Order cancelled successfully."}
