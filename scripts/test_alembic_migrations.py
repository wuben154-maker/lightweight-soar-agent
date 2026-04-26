#!/usr/bin/env python3
"""Alembic迁移正反向测试脚本。

【部署Agent·部署与运维】

测试流程：
1. 记录当前revision
2. downgrade base（回退到空库）
3. upgrade head（正向迁移到最新）
4. downgrade -1（回退一个版本）
5. upgrade head（再次正向）

输出：详细日志（SQL语句、执行时间、错误信息）
"""

import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# 添加项目根目录到sys.path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("alembic_test")


def run_test():
    """执行Alembic迁移测试。"""
    from alembic import command
    from alembic.config import Config

    ini_path = ROOT / "migrations" / "alembic.ini"
    if not ini_path.exists():
        logger.error(f"alembic.ini not found: {ini_path}")
        return False

    logger.info("=" * 80)
    logger.info("Alembic Migration Test - Start")
    logger.info(f"Config: {ini_path}")
    logger.info(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")
    logger.info("=" * 80)

    cfg = Config(str(ini_path))
    # 启用详细日志
    cfg.set_main_option("sqlalchemy.echo", "True")

    test_steps = [
        ("current", "显示当前revision"),
        ("downgrade", "base", "回退到空库"),
        ("current", "验证已回退到base"),
        ("upgrade", "head", "正向迁移到最新"),
        ("current", "验证已升级到head"),
        ("downgrade", "-1", "回退一个版本"),
        ("current", "验证已回退一个版本"),
        ("upgrade", "head", "再次正向迁移"),
        ("current", "验证最终状态"),
    ]

    success = True
    for step in test_steps:
        cmd_name = step[0]
        args = step[1:-1] if len(step) > 2 else ()
        description = step[-1]

        logger.info("-" * 80)
        logger.info(f"Step: {description}")
        logger.info(f"Command: alembic {cmd_name} {' '.join(args)}")
        logger.info("-" * 80)

        start = time.perf_counter()
        try:
            if cmd_name == "current":
                command.current(cfg, verbose=True)
            elif cmd_name == "upgrade":
                command.upgrade(cfg, args[0] if args else "head")
            elif cmd_name == "downgrade":
                command.downgrade(cfg, args[0] if args else "base")
            else:
                logger.warning(f"Unknown command: {cmd_name}")
                continue

            elapsed = time.perf_counter() - start
            logger.info(f"✓ Success (elapsed: {elapsed:.3f}s)")

        except Exception as exc:
            elapsed = time.perf_counter() - start
            logger.error(f"✗ Failed (elapsed: {elapsed:.3f}s): {exc}", exc_info=True)
            success = False
            break

    logger.info("=" * 80)
    if success:
        logger.info("Alembic Migration Test - PASSED")
    else:
        logger.error("Alembic Migration Test - FAILED")
    logger.info("=" * 80)

    return success


if __name__ == "__main__":
    success = run_test()
    sys.exit(0 if success else 1)
