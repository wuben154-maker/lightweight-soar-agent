"""【处置Agent·自动化处置】自动回滚调度器.

集成 APScheduler 实现每 5 分钟自动扫描回滚候选并执行到期回滚。
本机制强制开启，不可关闭。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

if TYPE_CHECKING:
    from .rollback_manager import RollbackManager

logger = logging.getLogger(__name__)

SCHEDULER_INTERVAL_MINUTES = 5


def build_rollback_scheduler(
    rollback_mgr: "RollbackManager",
    interval_minutes: int = SCHEDULER_INTERVAL_MINUTES,
) -> AsyncIOScheduler:
    """构建回滚调度器。

    Args:
        rollback_mgr: 回滚管理器实例
        interval_minutes: 调度间隔（分钟）

    Returns:
        配置好的 AsyncIOScheduler 实例
    """
    scheduler = AsyncIOScheduler(timezone="UTC")

    async def _tick() -> None:
        try:
            records = await rollback_mgr.tick()
            if records:
                logger.info(
                    "rollback tick: processed %d candidates, %d rolled back",
                    len(records),
                    sum(1 for r in records if r.status == "success"),
                )
        except Exception as exc:
            logger.exception("rollback tick failed: %s", exc)

    scheduler.add_job(
        _tick,
        trigger=IntervalTrigger(minutes=interval_minutes, timezone="UTC"),
        id="rollback_auto_rollback",
        name="自动回滚调度（5分钟检查）",
        replace_existing=True,
        max_instances=1,
    )

    return scheduler


def start_rollback_scheduler(
    rollback_mgr: "RollbackManager",
    interval_minutes: int = SCHEDULER_INTERVAL_MINUTES,
) -> AsyncIOScheduler:
    """启动回滚调度器（立即启动）。

    Args:
        rollback_mgr: 回滚管理器实例
        interval_minutes: 调度间隔（分钟）

    Returns:
        运行中的 AsyncIOScheduler 实例
    """
    scheduler = build_rollback_scheduler(rollback_mgr, interval_minutes)
    scheduler.start()
    logger.info(
        "rollback scheduler started (interval=%d min)",
        interval_minutes,
    )
    return scheduler
