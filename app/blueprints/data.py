"""Excel 导入导出蓝图（当前实现导入；导出为后续模块）。"""
import json
import time
import uuid
from datetime import date
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from app.config import get_data_dir
from app.extensions import get_db
from app.services import roster_import

bp = Blueprint("data", __name__, url_prefix="/data")

STAGING_TTL_SECONDS = 24 * 3600  # 暂存文件最长保留 24 小时


def _staging_dir() -> Path:
    d = get_data_dir() / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cleanup_staging() -> None:
    cutoff = time.time() - STAGING_TTL_SECONDS
    for p in _staging_dir().glob("*.json"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass


def _serialize(records: list[dict]) -> list[dict]:
    """把记录里的 date 转成字符串以便 JSON 暂存。"""
    out = []
    for rec in records:
        fields = {}
        for k, v in rec["fields"].items():
            fields[k] = {"__date__": v.isoformat()} if isinstance(v, date) else v
        out.append({**rec, "fields": fields})
    return out


def _deserialize(records: list[dict]) -> list[dict]:
    out = []
    for rec in records:
        fields = {}
        for k, v in rec["fields"].items():
            if isinstance(v, dict) and "__date__" in v:
                try:
                    fields[k] = date.fromisoformat(v["__date__"])
                except ValueError:
                    fields[k] = None
            else:
                fields[k] = v
        out.append({**rec, "fields": fields})
    return out


@bp.route("/import")
def import_page():
    _cleanup_staging()
    return render_template("data/import.html")


@bp.route("/import/template")
def download_template():
    buffer = roster_import.build_template()
    return send_file(
        buffer,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="员工花名册导入模板.xlsx",
    )


@bp.route("/import/preview", methods=["POST"])
def preview():
    _cleanup_staging()
    file = request.files.get("file")
    if file is None or not file.filename:
        flash("请选择要导入的文件", "error")
        return redirect(url_for("data.import_page"))
    lower = file.filename.lower()
    if not (lower.endswith(".xlsx") or lower.endswith(".xls")):
        flash("不支持的文件类型，请上传 .xlsx 或 .xls 文件", "error")
        return redirect(url_for("data.import_page"))

    update_existing = request.form.get("update_existing") == "1"
    try:
        records, _row_count = roster_import.parse_workbook(file.stream, file.filename)
    except roster_import.ImportError_ as e:
        flash(str(e), "error")
        return redirect(url_for("data.import_page"))
    except Exception as e:  # 文件损坏等
        flash(f"文件解析失败：{e}", "error")
        return redirect(url_for("data.import_page"))

    if not records:
        flash("文件中没有读到任何数据行", "error")
        return redirect(url_for("data.import_page"))

    plan = roster_import.build_plan(records, get_db(), update_existing)

    key = uuid.uuid4().hex
    payload = {
        "filename": file.filename,
        "update_existing": update_existing,
        "records": _serialize(records),
    }
    (_staging_dir() / f"{key}.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    return render_template(
        "data/preview.html", plan=plan, key=key, filename=file.filename,
        update_existing=update_existing,
    )


@bp.route("/import/confirm", methods=["POST"])
def confirm():
    key = (request.form.get("key") or "").strip()
    path = _staging_dir() / f"{key}.json"
    if not key or not path.exists():
        flash("导入会话不存在或已过期，请重新上传文件", "error")
        return redirect(url_for("data.import_page"))
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        flash("暂存数据读取失败，请重新上传文件", "error")
        return redirect(url_for("data.import_page"))

    records = _deserialize(payload["records"])
    db = get_db()
    # 确认时基于当前库状态重新生成计划（预览后字典/员工可能有变化）
    plan = roster_import.build_plan(records, db, payload["update_existing"])
    result = roster_import.commit_plan(plan, db)
    try:
        path.unlink()
    except OSError:
        pass
    return render_template(
        "data/result.html", result=result, plan=plan,
        filename=payload.get("filename", ""),
    )


@bp.route("/import/cancel", methods=["POST"])
def cancel():
    key = (request.form.get("key") or "").strip()
    path = _staging_dir() / f"{key}.json"
    if path.exists():
        try:
            path.unlink()
        except OSError:
            pass
    flash("已取消本次导入", "info")
    return redirect(url_for("data.import_page"))
