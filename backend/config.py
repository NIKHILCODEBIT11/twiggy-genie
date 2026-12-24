from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./twiggy.db"
    jwt_secret: str = "dev-secret-change-in-production-twiggy-2026"
    jwt_algorithm: str = "HS256"
    access_token_expire_hours: int = 24 * 7
    gemini_api_key: str = ""
    confirmation_ttl_seconds: int = 300  # 5 minutes
    high_value_threshold: float = 2000.0  # Double-confirm above ₹2,000

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
