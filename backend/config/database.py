"""Database engine and session configuration."""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Load root .env if present (no-op in Render where env vars are injected)
ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ROOT_ENV)

RAW_DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

# Handle accidental 'psql ...' or surrounding quotes copied from Neon Console
if RAW_DATABASE_URL.startswith("psql "):
    RAW_DATABASE_URL = RAW_DATABASE_URL[5:].strip()
RAW_DATABASE_URL = RAW_DATABASE_URL.strip("'\"")

if not RAW_DATABASE_URL:
    RAW_DATABASE_URL = "sqlite:///./kcg_database.db"
    print("⚠️ DATABASE_URL 未設定，暫時使用本地 SQLite (kcg_database.db)。")

# The root requirements install psycopg 3. Keep explicit driver choices intact.
if RAW_DATABASE_URL.startswith(("postgres://", "postgresql://")):
    SQLALCHEMY_DATABASE_URL = "postgresql+psycopg://" + RAW_DATABASE_URL.split("://", 1)[1]
else:
    SQLALCHEMY_DATABASE_URL = RAW_DATABASE_URL

IS_SQLITE = SQLALCHEMY_DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        connect_args={"check_same_thread": False},
    )
else:
    # Neon PostgreSQL sleeps after inactivity; pool_pre_ping prevents stale SSL 500 errors.
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=5,
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """Provide a transactional SQLAlchemy session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
