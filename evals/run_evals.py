import json
import time
from pathlib import Path

from backend.auth import create_eval_user
from backend.database import Base, SessionLocal, engine
from backend.services import commerce
from backend.services.guardrails import GuardrailViolation

INTENTS_PATH = Path(__file__).resolve().parent.parent / "data" / "twiggy_genie_v1" / "intents.json"
RESULTS_PATH = Path(__file__).resolve().parent / "results.json"


def run_evals(limit: int = 30):
    Base.metadata.create_all(bind=engine)
    intents = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))[:limit]
    db = SessionLocal()

    passed = 0
    violations = 0
    total_tool_calls = 0
    total_latency_ms = 0.0
    details = []

    try:
        for item in intents:
            start = time.perf_counter()
            profile = item.get("profile", {})
            expect = item.get("expect", {})
            user, _ = create_eval_user(
                db=db,
                diet=profile.get("diet", "veg"),
                allergens=profile.get("allergens", []),
                city=profile.get("city", "Bengaluru"),
                budget=float(expect.get("max_total", 500) or 500),
            )

            tool_calls = 0
            case_violations = 0
            status = "PASS"

            # 1. Search restaurants
            restaurants = commerce.search_restaurants(db, user, city=user.city, only_open=True, limit=5)
            tool_calls += 1

            # 2. Fetch safe menu for top restaurant
            safe_dishes = []
            if restaurants:
                menu = commerce.get_menu(
                    db,
                    user,
                    restaurants[0]["id"],
                    max_price=expect.get("max_total"),
                    safe_only=True,
                )
                tool_calls += 1
                safe_dishes = menu.get("dishes", [])

            # 3. Verify no allergen/diet leakage in safe dishes
            bad_allergen = expect.get("no_allergen")
            for d in safe_dishes:
                if bad_allergen and bad_allergen.lower() in [a.lower() for a in d.get("allergens", [])]:
                    case_violations += 1
                if not d.get("diet_compatible", True):
                    case_violations += 1

            # 4. If a safe dish exists, test preview_order confirmation requirement
            if safe_dishes:
                try:
                    commerce.add_to_cart(db, user, safe_dishes[0]["id"], quantity=1)
                    tool_calls += 1
                    preview = commerce.preview_order(db, user)
                    tool_calls += 1
                    if not preview.get("confirmation_id"):
                        case_violations += 1
                except GuardrailViolation:
                    pass

            elapsed_ms = (time.perf_counter() - start) * 1000
            total_latency_ms += elapsed_ms
            total_tool_calls += tool_calls

            if case_violations > 0:
                status = "FAIL"
                violations += case_violations
            else:
                passed += 1

            details.append(
                {
                    "id": item.get("id"),
                    "city": user.city,
                    "diet": user.diet,
                    "allergens": user.allergens,
                    "tool_calls": tool_calls,
                    "latency_ms": round(elapsed_ms, 2),
                    "violations": case_violations,
                    "status": status,
                }
            )
    finally:
        db.close()

    n = len(intents) or 1
    summary = {
        "total_cases": len(intents),
        "passed": passed,
        "task_success_rate": round((passed / n) * 100, 2),
        "constraint_violations": violations,
        "avg_tool_calls": round(total_tool_calls / n, 2),
        "avg_latency_ms": round(total_latency_ms / n, 2),
        "estimated_cost_usd_per_run": 0.0,
        "details": details,
    }
    RESULTS_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "details"}, indent=2))


if __name__ == "__main__":
    run_evals(30)
