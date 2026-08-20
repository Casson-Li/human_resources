"""数据库引擎与会话管理（直接使用 SQLAlchemy，不引入 Flask-SQLAlchemy）。"""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from flask import g


class Base(DeclarativeBase):
    """所有模型的基类。"""


engine = None
_session_factory = None


def init_db(db_path: str) -> None:
    """创建引擎、建表。在 create_app 时调用一次。"""
    global engine, _session_factory
    engine = create_engine(f"sqlite:///{db_path}", future=True)

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_conn, _record):
        # SQLite 默认不启用外键约束，手动打开
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    _session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    from app import models  # noqa: F401  确保模型注册到 Base.metadata
    Base.metadata.create_all(engine)


def get_db():
    """获取当前请求的数据库会话（惰性创建，请求结束自动关闭）。"""
    if "db_session" not in g:
        g.db_session = _session_factory()
    return g.db_session


def close_db(_exc=None):
    """注册到 app.teardown_appcontext。"""
    session = g.pop("db_session", None)
    if session is not None:
        session.close()
