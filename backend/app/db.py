from collections.abc import Generator
import logging

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.core.config import get_settings


engine = create_engine(get_settings().database_url, pool_pre_ping=True,
                      connect_args={"timeout": get_settings().db_connect_timeout_seconds},
                      pool_timeout=get_settings().db_pool_timeout_seconds)
logger = logging.getLogger(__name__)


def get_db() -> Generator[Engine, None, None]:
    yield engine


def check_database_connection() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("Database health check failed.")
        return False

