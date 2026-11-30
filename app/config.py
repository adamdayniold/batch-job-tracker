from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    stale_timeout_minutes: int = 60
    api_key: str
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
