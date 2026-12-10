from typing import List, Union, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AnyHttpUrl, validator

class Settings(BaseSettings):
    PROJECT_NAME: str = "DCollect API"
    API_V1_STR: str = "/api/v1"
    
    # CORS
    BACKEND_CORS_ORIGINS: List[AnyHttpUrl] = []

    @validator("BACKEND_CORS_ORIGINS", pre=True)
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> Union[List[str], str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",")]
        elif isinstance(v, (list, str)):
            return v
        raise ValueError(v)

    # MongoDB Settings
    MONGODB_URL: str = "mongodb://root:examplepassword@localhost:27017/?authSource=admin"
    MONGODB_DB_NAME: str = "dcollect"

    # Redis Settings
    REDIS_URL: str = "redis://localhost:6379"

    # MinIO Settings
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_PUBLIC_URL: Optional[str] = None
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadminpassword"
    MINIO_SECURE: bool = False

    # Security
    SECRET_KEY: str = "SUPER_SECRET_KEY_REPLACE_IN_PRODUCTION"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days for now

    # Email / SMTP
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM: Optional[str] = None
    SMTP_ENABLED: bool = False  # Set to True once SMTP credentials are configured

    CONTACT_ENQUIRY_EMAIL: str = "debuggerstechs@gmail.com"

    # Frontend URL (used in invitation links)
    FRONTEND_URL: str = "http://localhost:5173"

    # DAuth Settings (Debuggers Technologies DAuth)
    DAUTH_API_URL: str = "https://api.dauth.debuggerstechnologies.com"
    DAUTH_PORTAL_URL: str = "https://dauth.debuggerstechnologies.com"
    DAUTH_CLIENT_ID: str = "DAuth-FwDdJUzRGL0fGnjUKLWzLeAIlSpicaJEjRwrxZ24BOM"
    DAUTH_CLIENT_SECRET: str = "DAuth-Secret-yuMXVx8kW36DaPkKPF29S6hdeOnbEDeJuPkD_rdFkLPOhggHdsmXxmqf9O3xNklvjUCHdDOW6wkN8tUaKbnKLg"
    DAUTH_SECRET_KEY: str = ""
    DAUTH_REDIRECT_URI: str = "http://localhost:5173/auth/callback"
    DAUTH_CONTACT_CLIENT_SECRET: str = ""
    DAUTH_CONTACT_TEMPLATE_NAME: str = "dproducts_contact_template"
    DAUTH_INVITATION_TEMPLATE_NAME: str = "dcollect_memeber_req_template"

    @property
    def resolved_dauth_secret(self) -> str:
        for candidate in (self.DAUTH_SECRET_KEY, self.DAUTH_CLIENT_SECRET, self.DAUTH_CONTACT_CLIENT_SECRET):
            value = (candidate or "").strip()
            if value.startswith("dauth_sk_"):
                return value
        return (self.DAUTH_SECRET_KEY or self.DAUTH_CLIENT_SECRET or self.DAUTH_CONTACT_CLIENT_SECRET or "").strip()

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True)

settings = Settings()

