import os
from pathlib import Path
from typing import List, Optional
import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

CONFIG_DIR = Path(__file__).parent
ROOT_DIR = CONFIG_DIR.parent
DEFAULT_CONFIG_PATH = CONFIG_DIR / "default_config.yaml"


class AgentConfig(BaseModel):
    max_steps: int = 100
    default_confidence: float = 0.75
    retry_limit: int = 3
    reassess_on_failure: bool = True


class MouseConfig(BaseModel):
    smooth_movement: bool = True
    movement_duration: float = 0.12
    movement_jitter: float = 0.5
    click_delay: float = 0.04
    double_click_interval: float = 0.18
    drag_duration: float = 0.30
    scroll_speed: int = 100
    action_delay: float = 0.05


class KeyboardConfig(BaseModel):
    typing_delay: float = 0.015
    hotkey_delay: float = 0.05


class ScreenConfig(BaseModel):
    screenshot_interval: float = 0.3
    high_resolution_on_uncertainty: bool = True
    downscale_factor: float = 0.5
    multi_monitor_support: bool = True


class BrowserConfig(BaseModel):
    enabled: bool = True
    prefer_dom: bool = True
    headless: bool = False
    timeout_ms: int = 10000
    profile_directory: str = "Default"
    auto_select_profile: bool = True


class DesktopConfig(BaseModel):
    focus_delay: float = 0.15
    window_wait_timeout: float = 3.0


class SafetyConfig(BaseModel):
    require_approval_for_sensitive_actions: bool = True
    testing_mode: bool = True
    auto_approve_sensitive: bool = True
    failsafe_corner_enabled: bool = True
    dangerous_actions: List[str] = [
        "delete_file",
        "format_disk",
        "financial_transaction",
        "change_password",
        "send_email",
        "purchase",
    ]


class LoggingConfig(BaseModel):
    enabled: bool = True
    level: str = "INFO"
    replay_mode: bool = True
    replay_dir: str = "replays"
    retention_days: int = 7
    local_only: bool = True


class AppSettings(BaseSettings):
    ai_provider: str = Field(default="mock", alias="AI_PROVIDER")
    openai_api_key: Optional[str] = Field(default=None, alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o", alias="OPENAI_MODEL")
    gemini_api_key: Optional[str] = Field(default=None, alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash-lite", alias="GEMINI_MODEL")
    chrome_profile: str = Field(default="Default", alias="CHROME_PROFILE")

    dashboard_host: str = Field(default="127.0.0.1", alias="DASHBOARD_HOST")
    dashboard_port: int = Field(default=8000, alias="DASHBOARD_PORT")

    agent: AgentConfig = Field(default_factory=AgentConfig)
    mouse: MouseConfig = Field(default_factory=MouseConfig)
    keyboard: KeyboardConfig = Field(default_factory=KeyboardConfig)
    screen: ScreenConfig = Field(default_factory=ScreenConfig)
    browser: BrowserConfig = Field(default_factory=BrowserConfig)
    desktop: DesktopConfig = Field(default_factory=DesktopConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


def load_settings(yaml_path: Optional[Path] = None) -> AppSettings:
    """Load settings from YAML defaults, overridden by environment variables."""
    target_yaml = yaml_path or DEFAULT_CONFIG_PATH
    yaml_data = {}
    if target_yaml.exists():
        try:
            with open(target_yaml, "r", encoding="utf-8") as f:
                yaml_data = yaml.safe_load(f) or {}
        except Exception:
            yaml_data = {}

    settings = AppSettings(**yaml_data)
    return settings


# Global settings singleton
settings = load_settings()
