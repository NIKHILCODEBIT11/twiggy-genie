import json
from pathlib import Path

from backend.database import Base, SessionLocal, engine
from backend.models import Dish, Restaurant

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "twiggy_genie_v1"


def seed_database():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        restaurants_data = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
        dishes_data = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))

        for r in restaurants_data:
            existing = db.get(Restaurant, r["id"])
            if not existing:
                db.add(
                    Restaurant(
                        id=r["id"],
                        name=r["name"],
                        city=r["city"],
                        cuisine=r["cuisine"],
                        description=r.get("description", ""),
                        lat=r["lat"],
                        lng=r["lng"],
                        rating=r.get("rating", 4.0),
                        open_hours=r.get("open_hours", "10:00-23:00"),
                        is_open=bool(r.get("is_open", True)),
                        price_band=int(r.get("price_band", 2)),
                    )
                )
        db.commit()

        for d in dishes_data:
            existing = db.get(Dish, d["id"])
            if not existing:
                dish = Dish(
                    id=d["id"],
                    restaurant_id=d["restaurant_id"],
                    name=d["name"],
                    veg_type=d["veg_type"].strip().lower(),
                    jain_friendly=bool(d.get("jain_friendly", False)),
                    spice_level=int(d.get("spice_level", 2)),
                    price=float(d["price"]),
                    prep_minutes=int(d.get("prep_minutes", 15)),
                    rating=float(d.get("rating", 4.0)),
                )
                dish.allergens = d.get("allergens", [])
                db.add(dish)
        db.commit()

        r_count = db.query(Restaurant).count()
        d_count = db.query(Dish).count()
        print(f"Seed complete: {r_count} restaurants, {d_count} dishes loaded.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
