from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings

def build_database_url(settings):
    base_url = make_url(settings.database_url)

    if base_url.get_backend_name() != "postgresql":
        raise ValueError(
            "ENGINEOS requires PostgreSQL."
        )

    return base_url.set(
        drivername="postgresql+psycopg",
        username=(
            base_url.username
            or "ai_platform_user"
        ),
        password=(
            settings.postgres_password
            or base_url.password
        ),
        host=base_url.host or "localhost",
        port=base_url.port or 5432,
        database=(
            base_url.database
            or "ai_engineering_platform"
        ),
    )

settings = get_settings()

database_url = build_database_url(settings)

engine = create_engine(
    database_url,
    pool_pre_ping=True,
    hide_parameters=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)

def get_db():
    db = SessionLocal()

    try:
        yield db

    finally:
        db.close()