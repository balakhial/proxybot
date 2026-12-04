from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "ProxyBot"
    environment: str = "development"
    secret_key: str = "dev-only-change-me"
    admin_username: str = "admin"
    admin_password: str = "change-me"
    database_url: str = "sqlite:///./proxybot.db"
    timezone: str = "Asia/Tehran"
    post_times: str = "07:00,14:00,21:00"
    telegram_bot_token: str = ""
    telegram_channel_id: str = ""
    openai_api_key: str = ""
    pexels_api_key: str = ""
    telegram_api_id: int = 0
    telegram_api_hash: str = ""
    openai_model: str = "gpt-4.1-mini"
    auto_publish: bool = True
    stage1_safe_mode: bool = True
    log_level: str = "INFO"
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def schedule_times(self) -> list[str]:
        return [x.strip() for x in self.post_times.split(",") if x.strip()]

settings = Settings()
