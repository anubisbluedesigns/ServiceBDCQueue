from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    app_name: str = "Service BDC Queue"
    environment: str = "development"
    frontend_url: str = "http://localhost:3000"

    # Snowflake
    snowflake_account: str
    snowflake_user: str
    snowflake_private_key_pem: str      # full PEM content of rsa_key.p8
    snowflake_database: str = "CALL_LOGGER_DB"
    snowflake_schema: str = "SERVICE_BDC"
    snowflake_warehouse: str
    snowflake_role: str = "SYSADMIN"

    # Google OAuth
    google_client_id: str
    google_client_secret: str
    google_redirect_uri: str = "http://localhost:8000/auth/callback"

    # JWT (signs session tokens after Google login)
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480       # 8 hour work day

    class Config:
        env_file = ".env"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    return Settings()
