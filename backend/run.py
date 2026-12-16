"""本地启动入口：python -m backend.run（在仓库根目录执行）。"""

from __future__ import annotations

from . import create_app
from .config import load_settings


def main() -> None:
    settings = load_settings()
    app = create_app(settings)
    app.run(host=settings.host, port=settings.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
