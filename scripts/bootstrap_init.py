"""初始化引导：alembic 迁移 + 数据字典。

【部署Agent·部署与运维】
供 scripts/init.sh 在部署时调用；与 app/main.py lifespan 行为一致。
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
logger = logging.getLogger("soar.bootstrap")


def _run_alembic() -> bool:
    try:
        from alembic import command  # type: ignore
        from alembic.config import Config  # type: ignore
    except Exception as exc:
        logger.info("alembic 未安装，跳过：%s", exc)
        return True
    ini = ROOT / "alembic.ini"
    if not ini.exists():
        logger.info("alembic.ini 不存在，跳过迁移")
        return True
    try:
        command.upgrade(Config(str(ini)), "head")
        logger.info("alembic upgrade head: ok")
        return True
    except Exception as exc:
        logger.error("alembic upgrade 失败：%s", exc)
        return False


def _init_dict() -> bool:
    try:
        from core.bootstrap import init_data_dictionary  # type: ignore
    except Exception as exc:
        logger.info("data dictionary 模块未就绪，跳过：%s", exc)
        return True
    try:
        report = init_data_dictionary()
        logger.info("data dictionary 初始化完成：%s", report)
        return True
    except Exception as exc:
        logger.error("data dictionary 初始化失败：%s", exc)
        return False


def run() -> int:
    logging.basicConfig(level="INFO", format="[bootstrap] %(message)s")
    ok = _run_alembic() and _init_dict()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(run())
