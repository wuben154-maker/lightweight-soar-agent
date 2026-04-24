"""【处置Agent·自动化处置】执行器注册表（插件式）。"""

from __future__ import annotations

import builtins

from .base import ActionType, BaseExecutor


class ExecutorRegistry:
    def __init__(self) -> None:
        self._by_action: dict[ActionType, BaseExecutor] = {}
        self._all: list[BaseExecutor] = []

    def register(self, executor: BaseExecutor) -> None:
        if not executor.action_types:
            raise ValueError(f"executor {type(executor).__name__} declares no action_types")
        for at in executor.action_types:
            if at in self._by_action:
                raise ValueError(f"duplicate executor for action_type={at}")
            self._by_action[at] = executor
        self._all.append(executor)

    def get(self, action_type: ActionType) -> BaseExecutor | None:
        return self._by_action.get(action_type)

    def require(self, action_type: ActionType) -> BaseExecutor:
        ex = self.get(action_type)
        if ex is None:
            raise KeyError(f"no executor registered for {action_type}")
        return ex

    def list(self) -> builtins.list[BaseExecutor]:
        return list(self._all)
