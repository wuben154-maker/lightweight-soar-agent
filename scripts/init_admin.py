#!/usr/bin/env python3
"""初始化管理员账户。

【部署Agent·部署与运维】
功能：
- 检查是否已存在管理员账户
- 不存在时创建默认管理员（用户名、邮箱、密码可配置）
- 幂等：重复执行不会创建重复账户

使用：
    python -m scripts.init_admin
    python -m scripts.init_admin --username admin --email admin@example.com --password "SecurePass123"
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

# 确保项目根目录在 Python 路径中
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.db import get_sync_sessionmaker
from core.schemas import UserORM
from core.security import hash_password

logging.basicConfig(
    level=logging.INFO,
    format="[init_admin] %(levelname)s: %(message)s",
)
logger = logging.getLogger("soar.init_admin")


def _get_env(key: str, default: str) -> str:
    return os.getenv(key, default)


def create_admin_user(
    username: str,
    email: str | None,
    password: str,
    role: str = "admin",
) -> bool:
    """创建管理员账户。

    Returns:
        True 表示创建成功，False 表示已存在或失败。
    """
    maker = get_sync_sessionmaker()
    with maker() as session:
        # 检查是否已存在管理员
        from sqlalchemy import select, func

        stmt = select(func.count()).select_from(UserORM).where(
            UserORM.role == "admin"
        )
        count = session.execute(stmt).scalar() or 0

        if count > 0:
            logger.info("管理员账户已存在（%d 个 admin 角色用户），跳过创建", count)
            return False

        try:
            hashed = hash_password(password)
        except Exception as exc:
            logger.error("密码哈希失败：%s", exc)
            return False

        admin = UserORM(
            username=username,
            email=email,
            hashed_password=hashed,
            role=role,
            enabled=True,
        )
        session.add(admin)
        session.commit()
        logger.info(
            "管理员账户创建成功：username=%s, email=%s, role=%s",
            username,
            email,
            role,
        )
        return True


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化管理员账户")
    parser.add_argument(
        "--username",
        default=_get_env("DEFAULT_ADMIN_USERNAME", "admin"),
        help="管理员用户名",
    )
    parser.add_argument(
        "--email",
        default=_get_env("DEFAULT_ADMIN_EMAIL", "admin@example.com"),
        help="管理员邮箱",
    )
    parser.add_argument(
        "--password",
        default=_get_env("DEFAULT_ADMIN_PASSWORD", "ChangeMeOnFirstLogin!2026"),
        help="管理员密码（默认强制要求复杂度）",
    )
    args = parser.parse_args()

    # 验证密码复杂度
    from core.security import validate_password_strength

    try:
        validate_password_strength(args.password)
    except Exception as exc:
        logger.error("密码不符合复杂度要求：%s", exc)
        logger.error("密码要求：至少8位，包含大小写字母和数字")
        return 1

    try:
        ok = create_admin_user(
            username=args.username,
            email=args.email,
            password=args.password,
        )
        return 0 if ok else 0  # 即使跳过也算成功
    except Exception as exc:
        logger.exception("创建管理员账户失败：%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
