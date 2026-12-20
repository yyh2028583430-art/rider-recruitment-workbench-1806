from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://recruit:recruit_dev_pw@db:5432/recruit1806"
    test_database_url: str = "postgresql+asyncpg://recruit:recruit_dev_pw@db:5432/recruit1806_test"
    redis_url: str = "redis://redis:6379/0"
    jwt_secret: str = "dev_only_secret_replace_in_production_1806"
    jwt_expire_minutes: int = 480
    webhook_poll_interval_seconds: float = 1.0
    webhook_retry_base_seconds: float = 2.0
    webhook_max_attempts: int = 5
    webhook_timeout_seconds: float = 5.0
    testing: bool = False


settings = Settings()
