import pytest

from backend.auth import create_eval_user
from backend.database import Base, SessionLocal, engine
from backend.models import Dish, Restaurant
from backend.services import commerce
from backend.services.guardrails import GuardrailViolation


@pytest.fixture
def db():
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def test_confirmation_id_and_order_lifecycle(db):
    user, _ = create_eval_user(db, diet="nonveg", allergens=[], city="Bengaluru", budget=5000)
    dish = db.query(Dish).filter(Dish.id == "D0001").first()
    assert dish is not None
    rest = db.get(Restaurant, dish.restaurant_id)
    rest.is_open = True
    db.commit()

    # Cannot place order with invalid confirmation_id
    with pytest.raises(GuardrailViolation):
        commerce.place_order(db, user, "conf_invalid_123")

    # Add to cart -> preview -> place -> track -> cancel
    commerce.add_to_cart(db, user, "D0001", quantity=1)
    preview = commerce.preview_order(db, user)
    assert preview["confirmation_id"].startswith("conf_")

    order = commerce.place_order(db, user, preview["confirmation_id"])
    assert order["status"] == "PLACED"

    # Reusing the same confirmation_id must fail
    with pytest.raises(GuardrailViolation, match="already been used"):
        commerce.place_order(db, user, preview["confirmation_id"])

    tracked = commerce.track_order(db, user, order["order_id"])
    assert tracked["order_id"] == order["order_id"]

    cancelled = commerce.cancel_order(db, user, order["order_id"])
    assert cancelled["status"] == "CANCELLED"
