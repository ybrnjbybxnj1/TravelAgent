import os
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = "gpt-4"
    openai_temperature: float = 0.7

    chroma_persist_directory: str = "./data/chroma"

    max_agent_iterations: int = 3
    agent_timeout: int = 300

    enable_safety_checks: bool = True
    enable_prompt_injection_detection: bool = True

    fastapi_host: str = "0.0.0.0"
    fastapi_port: int = 8000

    log_level: str = "INFO"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
