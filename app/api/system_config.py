"""【Web UI Agent·系统配置】SystemConfig ORM 读写 API。

- GET    /api/v1/system-config           - 列出所有配置项
- GET    /api/v1/system-config/{key}    - 获取指定 key
- PUT    /api/v1/system-config/{key}    - 更新/创建配置项
- DELETE /api/v1/system-config/{key}    - 删除配置项（admin only）
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel

from core.auth import CurrentUser, require_admin
from core.db import get_session
from core.schemas import SystemConfigORM

router = APIRouter(prefix="/api/v1/system-config", tags=["system-config"])


class ConfigItem(BaseModel):
    key: str
    value: str
    type: str  # str | int | bool | json
    description: str | None


class ConfigUpdate(BaseModel):
    value: str
    type: str | None = "str"
    description: str | None = None


def _parse_value(value: str, type_: str):
    if type_ == "int":
        return int(value)
    if type_ == "bool":
        return value.lower() in ("true", "1", "yes")
    if type_ == "json":
        import json as _json
        return _json.loads(value)
    return value


@router.get("", response_model=list[ConfigItem])
async def list_configs(
    _: CurrentUser = Depends(require_admin),
    session=Depends(get_session),
) -> list[ConfigItem]:
    """列出所有系统配置项（admin only）。"""
    from sqlalchemy import select

    async with session.begin():
        rows = await session.execute(select(SystemConfigORM).order_by(SystemConfigORM.config_key))
        return [
            ConfigItem(
                key=r.config_key,
                value=r.config_value,
                type=r.config_type,
                description=r.description,
            )
            for r in rows.scalars()
        ]


@router.get("/{key}", response_model=ConfigItem)
async def get_config(
    key: str = Path(...),
    _: CurrentUser = Depends(require_admin),
    session=Depends(get_session),
) -> ConfigItem:
    """获取指定配置项（admin only）。"""
    from sqlalchemy import select

    async with session.begin():
        row = await session.execute(
            select(SystemConfigORM).where(SystemConfigORM.config_key == key)
        )
        r = row.scalar_one_or_none()
        if not r:
            raise HTTPException(404, detail="配置项不存在")
        return ConfigItem(key=r.config_key, value=r.config_value, type=r.config_type, description=r.description)


@router.put("/{key}", response_model=ConfigItem)
async def upsert_config(
    key: str = Path(...),
    req: ConfigUpdate = ...,
    _: CurrentUser = Depends(require_admin),
    session=Depends(get_session),
) -> ConfigItem:
    """更新或创建配置项（admin only）。"""
    from sqlalchemy import select

    async with session.begin():
        row = await session.execute(
            select(SystemConfigORM).where(SystemConfigORM.config_key == key)
        )
        r = row.scalar_one_or_none()
        if r:
            r.config_value = req.value
            if req.type is not None:
                r.config_type = req.type
            if req.description is not None:
                r.description = req.description
        else:
            r = SystemConfigORM(
                config_key=key,
                config_value=req.value,
                config_type=req.type or "str",
                description=req.description,
            )
            session.add(r)
        await session.flush()
        await session.refresh(r)
        return ConfigItem(key=r.config_key, value=r.config_value, type=r.config_type, description=r.description)


@router.delete("/{key}", status_code=204)
async def delete_config(
    key: str = Path(...),
    _: CurrentUser = Depends(require_admin),
    session=Depends(get_session),
) -> None:
    """删除配置项（admin only）。"""
    from sqlalchemy import select

    async with session.begin():
        row = await session.execute(
            select(SystemConfigORM).where(SystemConfigORM.config_key == key)
        )
        r = row.scalar_one_or_none()
        if not r:
            raise HTTPException(404, detail="配置项不存在")
        await session.delete(r)
