
import os

from dotenv import load_dotenv

load_dotenv()

# Default Groq credentials — read from environment, never exposed to clients.
GROQ_API_KEY: str | None = os.getenv("GROQ_API_KEY")
GROQ_DEFAULT_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "127.0.0.1"),
    "port": int(os.getenv("DB_PORT", "5432")),
    "dbname": os.getenv("DB_NAME", "skill_normalization"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD"),
    "sslmode": "require",
}

CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

