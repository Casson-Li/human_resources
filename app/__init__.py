"""应用工厂。"""
from flask import Flask

from app.config import APP_NAME, APP_VERSION, get_db_path
from app.extensions import close_db, init_db


def create_app() -> Flask:
    app = Flask(__name__)
    # 本地单机单用户应用，不对外网开放，密钥仅用于 session 签名
    app.config["SECRET_KEY"] = "hr-local-secret"
    app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 上传文件上限 20MB

    # 模板全局变量与过滤器
    from app.enums import node_type_default_child_label

    app.jinja_env.globals["app_name"] = APP_NAME
    app.jinja_env.globals["app_version"] = APP_VERSION
    app.jinja_env.globals["default_child_label"] = node_type_default_child_label
    app.jinja_env.filters["iso"] = lambda v: v.isoformat() if v else ""

    # 初始化数据库（不存在则自动创建文件与表结构）
    init_db(str(get_db_path()))
    app.teardown_appcontext(close_db)

    from app.blueprints.dashboard import bp as dashboard_bp
    from app.blueprints.data import bp as data_bp
    from app.blueprints.dicts import bp as dicts_bp
    from app.blueprints.employees import bp as employees_bp
    from app.blueprints.org import bp as org_bp
    from app.blueprints.reminders import bp as reminders_bp
    from app.blueprints.reminders import reminder_count

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(employees_bp)
    app.register_blueprint(dicts_bp)
    app.register_blueprint(org_bp)
    app.register_blueprint(data_bp)
    app.register_blueprint(reminders_bp)

    # 导航栏待办提醒角标（每次请求实时计算）
    @app.context_processor
    def inject_reminder_badge():
        try:
            return {"nav_reminder_count": reminder_count()}
        except Exception:
            return {"nav_reminder_count": 0}

    return app
