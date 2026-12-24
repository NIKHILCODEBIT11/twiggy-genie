from typing import Any, List, Optional
from pydantic import BaseModel, Field


class SignupRequest(BaseModel):
    email: str
    password: str
    name: str = "Twiggy User"
    city: str = "Bengaluru"
    address: str = "Indiranagar, Bengaluru"
    lat: float = 12.9716
    lng: float = 77.5946
    diet: str = "veg"  # veg | jain | eggetarian | nonveg
    allergens: List[str] = Field(default_factory=list)
    budget: float = 500.0


class LoginRequest(BaseModel):
    email: str
    password: str


class EvalTokenRequest(BaseModel):
    diet: str = "veg"  # veg | jain | eggetarian | nonveg
    allergens: List[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: float = 500.0


class TokenResponse(BaseModel):
    token: str
    user_id: Optional[int] = None


class UserProfileResponse(BaseModel):
    id: int
    email: str
    name: str
    city: str
    address: str
    diet: str
    allergens: List[str]
    budget: float


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = "default"
    history: List[dict[str, Any]] = Field(default_factory=list)
