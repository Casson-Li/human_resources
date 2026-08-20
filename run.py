"""启动入口。

开发：python run.py
将来打包成 exe 后，双击即运行本文件。

使用 waitress 作为生产级 WSGI 服务器（而非 Flask 自带开发服务器），
不显示"development server"警告，更适合打包分发给最终用户。
若环境未安装 waitress，则自动回退到 Flask 开发服务器。
"""
import sys
import threading
import webbrowser

from app import create_app
from app.config import APP_NAME, APP_VERSION, get_db_path

HOST = "127.0.0.1"
PORT = 5000

app = create_app()


def main() -> None:
    url = f"http://{HOST}:{PORT}"
    print(f"{APP_NAME} v{APP_VERSION}")
    print(f"数据库位置：{get_db_path()}")
    print(f"浏览器访问：{url}")
    print("程序运行中，关闭本窗口将停止系统。")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    try:
        from waitress import serve

        print(f"waitress 生产服务器已启动：{url}")
        serve(app, host=HOST, port=PORT, threads=8, ident="hr-system")
    except ImportError:
        print("未检测到 waitress，回退到 Flask 开发服务器（仅供开发调试）。")
        app.run(host=HOST, port=PORT, debug=False)


if __name__ == "__main__":
    main()
