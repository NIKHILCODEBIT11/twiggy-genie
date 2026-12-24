import datetime
import json
from typing import List

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from backend.database import Base


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(120), default="Twiggy User")
    city = Column(String(80), default="Bengaluru", nullable=False)
    address = Column(String(255), default="Indiranagar, Bengaluru")
    lat = Column(Float, default=12.9716)
    lng = Column(Float, default=77.5946)
    diet = Column(String(32), default="veg", nullable=False)  # veg | jain | eggetarian | nonveg
    allergens_json = Column(Text, default="[]", nullable=False)
    budget = Column(Float, default=500.0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    @property
    def allergens(self) -> List[str]:
        return json.loads(self.allergens_json or "[]")

    @allergens.setter
    def allergens(self, value: List[str]):
        cleaned = sorted({a.strip().lower() for a in (value or []) if a.strip()})
        self.allergens_json = json.dumps(cleaned)


class Restaurant(Base):
    __tablename__ = "restaurants"

    id = Column(String(16), primary_key=True, index=True)  # R001..R120
    name = Column(String(200), nullable=False, index=True)
    city = Column(String(80), nullable=False, index=True)
    cuisine = Column(String(100), nullable=False, index=True)
    description = Column(Text, default="")
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    rating = Column(Float, default=4.0)
    open_hours = Column(String(64), default="10:00-23:00")
    is_open = Column(Boolean, default=True, index=True)
    price_band = Column(Integer, default=2)

    dishes = relationship("Dish", back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"

    id = Column(String(16), primary_key=True, index=True)  # D0001..D3000
    restaurant_id = Column(String(16), ForeignKey("restaurants.id"), nullable=False, index=True)
    name = Column(String(200), nullable=False, index=True)
    veg_type = Column(String(20), nullable=False, index=True)  # veg | egg | nonveg
    jain_friendly = Column(Boolean, default=False, index=True)
    spice_level = Column(Integer, default=2)  # 1..5
    allergens_json = Column(Text, default="[]", nullable=False)
    price = Column(Float, nullable=False)
    prep_minutes = Column(Integer, default=15)
    rating = Column(Float, default=4.0)

    restaurant = relationship("Restaurant", back_populates="dishes")

    @property
    def allergens(self) -> List[str]:
        return json.loads(self.allergens_json or "[]")

    @allergens.setter
    def allergens(self, value: List[str]):
        cleaned = sorted({a.strip().lower() for a in (value or []) if a.strip()})
        self.allergens_json = json.dumps(cleaned)


class CartItem(Base):
    __tablename__ = "cart_items"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    restaurant_id = Column(String(16), ForeignKey("restaurants.id"), nullable=False)
    dish_id = Column(String(16), ForeignKey("dishes.id"), nullable=False)
    quantity = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    dish = relationship("Dish")
    restaurant = relationship("Restaurant")


class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"

    id = Column(String(64), primary_key=True, index=True)  # confirmation_id
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    cart_snapshot_json = Column(Text, nullable=False)
    cart_hash = Column(String(64), nullable=False)
    total_amount = Column(Float, nullable=False)
    requires_extra_confirmation = Column(Boolean, default=False)
    used = Column(Boolean, default=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Order(Base):
    __tablename__ = "orders"

    id = Column(String(32), primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    restaurant_id = Column(String(16), ForeignKey("restaurants.id"), nullable=False)
    items_json = Column(Text, nullable=False)
    total_amount = Column(Float, nullable=False)
    delivery_eta_minutes = Column(Integer, nullable=False)
    status = Column(String(32), default="PLACED", nullable=False)
    # PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED | CANCELLED
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
