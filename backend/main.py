from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from backend.agent.genie import run_genie_turn
from backend.auth import (
    create_access_token,
    create_eval_user,
    get_current_user,
    hash_password,
    normalize_diet,
    verify_password,
)
from backend.database import Base, engine, get_db
from backend.models import User
from backend.schemas import (
    ChatRequest,
    EvalTokenRequest,
    LoginRequest,
    SignupRequest,
    TokenResponse,
    UserProfileResponse,
)
from backend.services import commerce
from backend.services.guardrails import GuardrailViolation
from backend.services.mcp_server import MCPAuthMiddleware, mcp, mcp_app


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie API & MCP Server",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(MCPAuthMiddleware)


@app.get("/health")
def health():
    return {"status": "ok", "service": "twiggy-genie"}


# ---------------- Required Automated Test Contract ----------------
@app.post("/api/eval/token", response_model=TokenResponse)
def eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)):
    user, token = create_eval_user(
        db=db,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
    )
    return TokenResponse(token=token, user_id=user.id)


# ---------------- Standard Auth & Profile ----------------
@app.post("/api/auth/signup", response_model=TokenResponse, status_code=201)
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == payload.email.lower()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered.")

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        name=payload.name,
        city=payload.city,
        address=payload.address,
        lat=payload.lat,
        lng=payload.lng,
        diet=normalize_diet(payload.diet),
        budget=payload.budget,
    )
    user.allergens = payload.allergens
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenResponse(token=create_access_token(user.id, user.email), user_id=user.id)


@app.post("/api/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    return TokenResponse(token=create_access_token(user.id, user.email), user_id=user.id)


@app.get("/api/profile", response_model=UserProfileResponse)
def get_profile(user: User = Depends(get_current_user)):
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        city=user.city,
        address=user.address,
        diet=user.diet,
        allergens=user.allergens,
        budget=user.budget,
    )


# ---------------- Commerce REST API ----------------
@app.get("/api/restaurants")
def list_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    only_open: bool = True,
    max_price_band: Optional[int] = None,
    limit: int = 10,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.search_restaurants(
        db, user, city, cuisine, query, min_rating, only_open, max_price_band, limit
    )


@app.get("/api/restaurants/{restaurant_id}/menu")
def restaurant_menu(
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[float] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    safe_only: bool = True,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.get_menu(db, user, restaurant_id, veg_only, max_price, min_spice, max_spice, safe_only)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/cart/items")
def add_cart_item(
    dish_id: str,
    quantity: int = 1,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.add_to_cart(db, user, dish_id, quantity)
    except GuardrailViolation as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/cart")
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return commerce.view_cart(db, user)


@app.post("/api/orders/preview")
def preview_user_order(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return commerce.preview_order(db, user)
    except (GuardrailViolation, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/orders")
def place_user_order(
    confirmation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.place_order(db, user, confirmation_id)
    except GuardrailViolation as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/orders/{order_id}")
def get_order_status(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.track_order(db, user, order_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/orders/{order_id}/cancel")
def cancel_user_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce.cancel_order(db, user, order_id)
    except GuardrailViolation as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---------------- Genie Agent Chat ----------------
@app.post("/api/chat")
def chat_with_genie(
    payload: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return run_genie_turn(
        db=db,
        user=user,
        message=payload.message,
        history=payload.history,
    )


# Mount Streamable HTTP MCP Server at /mcp
app.mount("/mcp", mcp_app)
