import datetime
import uuid
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, Header, status
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import User

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

CITY_COORDS = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(user_id: int, email: str) -> str:
    expire = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        hours=settings.access_token_expire_hours
    )
    payload = {"sub": str(user_id), "email": email, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired token: {exc}",
        )


def get_user_from_token(token: str, db: Session) -> User:
    payload = decode_token(token)
    user_id = int(payload.get("sub", 0))
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found for token",
        )
    return user


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization Bearer header",
        )
    token = authorization.split(" ", 1)[1].strip()
    return get_user_from_token(token, db)


def normalize_diet(diet: str) -> str:
    d = (diet or "veg").strip().lower().replace("-", "").replace(" ", "")
    if d in {"veg", "vegetarian"}:
        return "veg"
    if d == "jain":
        return "jain"
    if d in {"eggetarian", "egg"}:
        return "eggetarian"
    if d in {"nonveg", "nonvegetarian"}:
        return "nonveg"
    return "veg"


def create_eval_user(
    db: Session,
    diet: str = "veg",
    allergens: Optional[list[str]] = None,
    city: str = "Bengaluru",
    budget: float = 500.0,
) -> tuple[User, str]:
    lat, lng = CITY_COORDS.get((city or "Bengaluru").strip().lower(), (12.9716, 77.5946))
    email = f"eval_{uuid.uuid4().hex[:10]}@twiggy.local"
    user = User(
        email=email,
        password_hash=hash_password(uuid.uuid4().hex),
        name="Eval User",
        city=city or "Bengaluru",
        address=f"Central {city or 'Bengaluru'}",
        lat=lat,
        lng=lng,
        diet=normalize_diet(diet),
        budget=float(budget),
    )
    user.allergens = allergens or []
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, user.email)
    return user, token
