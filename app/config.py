from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr, EmailStr


ENV_FILE_PATH = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):

    # Database Configuration
    DATABASE_URL: str

    # Email Configuration
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 465
    SMTP_USER: EmailStr
    SMTP_PASSWORD: SecretStr
    SMTP_FROM_NAME: str = "KoForge"

    # Default Enquiry Recipients
    CONTACT_RECEIVER_EMAIL: EmailStr
    CONSULTATION_RECEIVER_EMAIL: EmailStr
    CAREERS_RECEIVER_EMAIL: EmailStr | None = None

    # Service-Based Email Recipients
    ENGINEERING_RECEIVER_EMAIL: EmailStr | None = None
    AUTOMATION_RECEIVER_EMAIL: EmailStr | None = None
    SOFTWARE_RECEIVER_EMAIL: EmailStr | None = None
    INTEGRATION_RECEIVER_EMAIL: EmailStr | None = None
    MAINTENANCE_RECEIVER_EMAIL: EmailStr | None = None
    RECAPTCHA_SECRET_KEY: SecretStr

    # JWT & Recruitment Configuration
    JWT_SECRET_KEY: SecretStr
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:5174,http://127.0.0.1:5174"
    )
    PUBLIC_UPLOAD_DIR: str = "uploads"
    PRIVATE_MEDIA_DIR: str = "private_uploads"

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH)
    )


settings = Settings()
