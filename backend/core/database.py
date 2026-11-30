"""
Database connection management - async SQLAlchemy supporting PostgreSQL (asyncpg)
with automatic fallback to SQLite (aiosqlite) for standalone local development.
"""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine, text
from backend.core.config import settings
from backend.models.database import Base
import structlog

logger = structlog.get_logger(__name__)

# Connection state tracker
db_connection_state = {
    "is_connected": False,
    "dialect": "unknown",
    "fallback_active": False,
    "engine_url": settings.database_url,
    "last_error": None,
}


def _create_engine_pair(async_url: str, sync_url: str = None):
    """Create async and sync engine pair for a database URL."""
    is_sqlite = "sqlite" in async_url
    if is_sqlite:
        a_eng = create_async_engine(
            async_url,
            echo=settings.debug,
            connect_args={"check_same_thread": False, "timeout": 30.0},
        )
        s_url = sync_url or async_url.replace("+aiosqlite", "")
        s_eng = create_engine(
            s_url,
            echo=settings.debug,
            connect_args={"check_same_thread": False, "timeout": 30.0},
        )
    else:
        a_eng = create_async_engine(
            async_url,
            echo=settings.debug,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
        )
        s_url = sync_url or settings.sync_database_url
        s_eng = create_engine(
            s_url,
            echo=settings.debug,
            pool_size=5,
            max_overflow=10,
        )

    session_maker = async_sessionmaker(
        bind=a_eng,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )
    return a_eng, s_eng, session_maker


def _is_postgres_available() -> bool:
    """Quick socket check to verify if PostgreSQL is listening on port 5432 (avoids 4s asyncpg timeout)."""
    if "sqlite" in settings.database_url.lower():
        return False
    import socket
    try:
        with socket.create_connection(("localhost", 5432), timeout=0.15):
            return True
    except Exception:
        return False


# Initialize primary engines based on configured settings with fast local SQLite fallback
_initial_async_url = settings.database_url
_initial_sync_url = settings.sync_database_url
if "postgresql" in _initial_async_url.lower() and not _is_postgres_available():
    _initial_async_url = "sqlite+aiosqlite:///./reverse_engineering.db"
    _initial_sync_url = "sqlite:///./reverse_engineering.db"

async_engine, sync_engine, AsyncSessionLocal = _create_engine_pair(
    _initial_async_url, _initial_sync_url
)


async def get_db() -> AsyncSession:
    """FastAPI dependency yielding an active async DB session."""
    if not db_connection_state["is_connected"]:
        try:
            await init_db()
        except Exception:
            pass

    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def _migrate_projects_sdlc_column(conn):
    """
    Safely and idempotently migrates projects table to include current_sdlc_mode.
    1. Inspects existing schema via PRAGMA (SQLite) or information_schema (Postgres).
    2. Runs ALTER TABLE only if current_sdlc_mode is absent.
    3. Backfills any NULL values to 'reverse_engineering'.
    4. Verifies migration success with explicit check.
    """
    dialect_name = conn.dialect.name.lower()
    column_exists = False

    if "sqlite" in dialect_name:
        res = await conn.execute(text("PRAGMA table_info(projects)"))
        rows = res.fetchall()
        for r in rows:
            # PRAGMA table_info tuple: (cid, name, type, notnull, dflt_value, pk)
            if len(r) > 1 and r[1] == "current_sdlc_mode":
                column_exists = True
                break
    else:
        res = await conn.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'projects' AND column_name = 'current_sdlc_mode'"
        ))
        if res.fetchone():
            column_exists = True

    if not column_exists:
        logger.info("Migrating schema: adding current_sdlc_mode to projects table")
        await conn.execute(text(
            "ALTER TABLE projects ADD COLUMN current_sdlc_mode VARCHAR(64) DEFAULT 'reverse_engineering'"
        ))

    # Ensure any preexisting records without mode are assigned default mode
    await conn.execute(text(
        "UPDATE projects SET current_sdlc_mode = 'reverse_engineering' WHERE current_sdlc_mode IS NULL"
    ))

    # Verification check: ensure column is queryable
    await conn.execute(text("SELECT current_sdlc_mode FROM projects LIMIT 1"))
    logger.debug("SDLC projects schema verification passed")


async def _migrate_generated_documents_columns(conn):
    """Safely and idempotently migrates generated_documents table for Phase 7."""
    dialect_name = conn.dialect.name.lower()
    has_structured_content = False
    table_exists = False

    if "sqlite" in dialect_name:
        res = await conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='generated_documents'"))
        if res.fetchone():
            table_exists = True
            info_res = await conn.execute(text("PRAGMA table_info(generated_documents)"))
            for r in info_res.fetchall():
                if len(r) > 1 and r[1] == "structured_content":
                    has_structured_content = True
                    break
    else:
        res = await conn.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_name = 'generated_documents'"
        ))
        if res.fetchone():
            table_exists = True
            col_res = await conn.execute(text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'generated_documents' AND column_name = 'structured_content'"
            ))
            if col_res.fetchone():
                has_structured_content = True

    if table_exists and not has_structured_content:
        col_type = "JSONB" if "postgres" in dialect_name else "JSON"
        logger.info("Migrating schema: adding structured_content to generated_documents table")
        await conn.execute(text(f"ALTER TABLE generated_documents ADD COLUMN structured_content {col_type}"))


async def init_db():
    """
    Initialize database tables.
    Attempts primary PostgreSQL connection; if unreachable, falls back to local SQLite.
    """
    global async_engine, sync_engine, AsyncSessionLocal, db_connection_state

    # 1. Try primary database connection
    try:
        async with async_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await _migrate_projects_sdlc_column(conn)
            await _migrate_generated_documents_columns(conn)
        is_sqlite = "sqlite" in str(async_engine.url).lower()
        db_connection_state["is_connected"] = True
        db_connection_state["dialect"] = "sqlite" if is_sqlite else async_engine.dialect.name
        db_connection_state["fallback_active"] = is_sqlite
        db_connection_state["engine_url"] = str(async_engine.url)
        logger.info("Database initialized successfully", dialect=db_connection_state["dialect"])
        return
    except Exception as primary_exc:
        db_connection_state["last_error"] = str(primary_exc)
        logger.warning(
            "Primary database connection failed. Falling back to local SQLite",
            configured_url=settings.database_url,
            error=str(primary_exc),
        )

    # 2. Fallback to local SQLite so development and tests never break
    try:
        fallback_async = "sqlite+aiosqlite:///./reverse_engineering.db"
        fallback_sync = "sqlite:///./reverse_engineering.db"
        async_engine, sync_engine, AsyncSessionLocal = _create_engine_pair(
            fallback_async, fallback_sync
        )
        async with async_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await _migrate_projects_sdlc_column(conn)
            await _migrate_generated_documents_columns(conn)
        db_connection_state["is_connected"] = True
        db_connection_state["dialect"] = "sqlite"
        db_connection_state["fallback_active"] = True
        db_connection_state["engine_url"] = fallback_async
        logger.info(
            "Local SQLite database initialized successfully",
            database="reverse_engineering.db",
        )
    except Exception as fallback_exc:
        db_connection_state["is_connected"] = False
        db_connection_state["last_error"] = str(fallback_exc)
        logger.error("Database initialization failed completely", error=str(fallback_exc))
        raise fallback_exc


async def check_db_health() -> dict:
    """Check database liveness."""
    try:
        async with async_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {
            "status": "healthy",
            "dialect": db_connection_state["dialect"],
            "fallback_active": db_connection_state["fallback_active"],
        }
    except Exception as e:
        return {
            "status": "unavailable",
            "error": str(e),
            "fallback_active": db_connection_state["fallback_active"],
        }


async def close_db():
    """Close engine connections on shutdown."""
    await async_engine.dispose()
    logger.info("Database connections closed")
