"""应用配置。

数据目录规则（为将来打包 exe 设计）：
- 开发环境：项目根目录下的 data/
- PyInstaller 打包后：exe 所在目录下的 data/
数据库文件永远放在数据目录里，不与程序代码/可执行文件混在一起，
方便使用者备份（拷走 data 文件夹）和升级（只替换程序）。
"""
import os
import sys
from pathlib import Path

APP_NAME = "人事管理系统"
APP_VERSION = "0.1.0"


def get_base_dir() -> Path:
    """程序根目录：打包后为 exe 所在目录，开发时为项目根目录。"""
    if getattr(sys, "frozen", False):  # PyInstaller 打包后
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    """数据目录（存放 SQLite 数据库），不存在则创建。"""
    data_dir = get_base_dir() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_db_path() -> Path:
    # 支持环境变量覆盖（冒烟测试用，避免污染正式数据库）
    override = os.environ.get("HR_DB_PATH")
    if override:
        return Path(override)
    return get_data_dir() / "hr.db"
