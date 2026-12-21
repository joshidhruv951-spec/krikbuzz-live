import os
from dotenv import load_dotenv

load_dotenv()

raw_db_url = os.getenv("DATABASE_URL", "").strip()

if raw_db_url.startswith("psql "):
    raw_db_url = raw_db_url[5:].strip()
raw_db_url = raw_db_url.strip("'").strip('"').strip()

if not raw_db_url:
    raw_db_url = "sqlite:///./krikbuzz.db"

if raw_db_url.startswith("postgres://"):
    raw_db_url = raw_db_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif raw_db_url.startswith("postgresql://"):
    raw_db_url = raw_db_url.replace("postgresql://", "postgresql+psycopg2://", 1)

DATABASE_URL = raw_db_url

JWT_SECRET = os.getenv("JWT_SECRET", "krikbuzz-dev-secret-change-in-prod")
JWT_ALGORITHM = "HS256"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
REDIS_URL = os.getenv("REDIS_URL", "")
CORS_ORIGINS = [
    o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",")
]
