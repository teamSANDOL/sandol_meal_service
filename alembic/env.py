import os
import asyncio
import sys
from logging.config import fileConfig
from sqlalchemy import create_engine
from sqlalchemy.engine.url import make_url
from sqlalchemy import pool
from alembic import context
from dotenv import load_dotenv

from app.config import Config

load_dotenv()

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip() or Config.DATABASE_URL
print(f"🔗 DATABASE_URL: {DATABASE_URL}")
if not DATABASE_URL:
    raise ValueError("❌ DATABASE_URL 환경 변수가 설정되지 않았습니다.")

config = context.config
url = make_url(DATABASE_URL)
if url.drivername.startswith("postgresql+asyncpg"):
    url = url.set(drivername="postgresql")  # alembic은 sync driver 사용
config.set_main_option("sqlalchemy.url", str(url))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

from app.database import Base
from app.models.meals import NonEscapedJSON

target_metadata = Base.metadata


def render_item(type_, obj, autogen_context):
    """Alembic이 마이그레이션 파일을 생성할 때 커스텀 타입을 자동으로 인식"""
    if isinstance(obj, NonEscapedJSON):
        autogen_context.imports.add(
            "from app.models.meals import NonEscapedJSON"
        )
        return "NonEscapedJSON()"
    return False


connectable = create_engine(url, poolclass=pool.NullPool, future=True)


def run_migrations_offline():
    """오프라인 모드에서 마이그레이션 실행"""
    context.configure(
        url=str(url),
        target_metadata=target_metadata,
        render_item=render_item,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_item=render_item,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    print("🚀 Running migrations in OFFLINE mode...")
    run_migrations_offline()
else:
    print("🚀 Running migrations in ONLINE mode...")
    run_migrations_online()
