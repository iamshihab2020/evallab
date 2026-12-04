from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str = ""
    GROQ_API_KEY: str = ""
    # The owner key. Empty means no auth at all (local dev).
    EVALLAB_API_KEY: str = ""
    # When true, read-only requests need no key and every write still needs the
    # owner key. This is the hosted demo: visitors look, only the owner changes.
    EVALLAB_PUBLIC_READ: bool = False
    # Matches the frontend dev server port in apps/web/package.json.
    CORS_ORIGINS: str = "http://localhost:3030"
    # Let a run call its agent at an OpenAI-compatible address the owner gives,
    # with a key held for that run only (services/endpoints.py). Off by default:
    # on a hosted API it makes the server send requests where the caller says.
    ALLOW_CUSTOM_ENDPOINTS: bool = False
    # Also allow http and private addresses (localhost, 10.x, 192.168.x). Only
    # for an API on the same machine as the model server, such as Ollama.
    ALLOW_PRIVATE_ENDPOINTS: bool = False

    def cors_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


settings = Settings()


# Groq retires models on a schedule: llama-3.3-70b-versatile and
# llama-3.1-8b-instant were shut down on 2026-08-16, and every call to them now
# returns 404 model_not_found. gpt-oss-120b is Groq's production replacement.
# (Preview models are avoided on purpose: Groq says they "may be discontinued at
# short notice".) Changing DEFAULT_MODEL does not touch existing agents — their
# versions pin the model they were created with, so edit an agent to move it.
DEFAULT_MODEL = "openai/gpt-oss-120b"
RETIRED_MODELS = frozenset({"llama-3.3-70b-versatile", "llama-3.1-8b-instant"})
