"""工具权限契约、按需 Schema 加载、写入清只读缓存纪律与恢复熔断器

核心契约：
1. 每项工具显式声明 `is_readonly`、`deterministic` 与 `invalidates_readonly_cache`（写入型工具默认强制置 True）；
2. 提示词仅注入单行工具索引（`format_prompt_index()`），用到才按需调用 `load_schema(name)` 展开完整 Schema；
3. 任意写入或声明 `invalidates_readonly_cache=True` 的工具执行完毕后，强制清空只读工具缓存并递增 epoch；
4. 连续 `max_stale_rounds`（默认 8）轮未产生有效新观察指纹时触发恢复熔断，防止无意义死循环。
"""
from __future__ import annotations

import hashlib
import inspect
import json
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable


class StaleLoopCircuitError(RuntimeError):
    """连续多轮工具调用未产生有效新观察，触发恢复熔断。"""


@dataclass(frozen=True)
class ToolContract:
    name: str
    summary: str
    description: str
    input_schema: dict[str, Any]
    is_readonly: bool = True
    deterministic: bool = True
    invalidates_readonly_cache: bool = False

    def __post_init__(self) -> None:
        if not self.is_readonly and not self.invalidates_readonly_cache:
            object.__setattr__(self, "invalidates_readonly_cache", True)

    def to_mcp_tool(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {
                "readOnlyHint": self.is_readonly,
                "idempotentHint": self.is_readonly and self.deterministic,
                "destructiveHint": not self.is_readonly,
            },
        }


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)


class ReadonlyToolCache:
    """只读工具结果缓存：记录失效 epoch 供写入路径和审计校验。"""

    def __init__(self, *, max_entries: int = 512) -> None:
        self._max_entries = max(16, max_entries)
        self._store: dict[str, tuple[float, Any]] = {}
        self.epoch: int = 0
        self.invalidations: int = 0
        self.hits: int = 0
        self.misses: int = 0

    def _make_key(self, name: str, args: dict[str, Any]) -> str:
        return f"{name}:{_canonical_json(args or {})}"

    def get(self, name: str, args: dict[str, Any]) -> tuple[bool, Any]:
        key = self._make_key(name, args)
        entry = self._store.get(key)
        if entry is None:
            self.misses += 1
            return False, None
        exp, val = entry
        if time.monotonic() > exp:
            self._store.pop(key, None)
            self.misses += 1
            return False, None
        self.hits += 1
        return True, val

    def set(self, name: str, args: dict[str, Any], value: Any, *, ttl: float = 60.0) -> None:
        if len(self._store) >= self._max_entries:
            oldest_key = next(iter(self._store), None)
            if oldest_key is not None:
                self._store.pop(oldest_key, None)
        self._store[self._make_key(name, args)] = (time.monotonic() + max(1.0, ttl), value)

    def invalidate_all(self) -> int:
        cleared = len(self._store)
        self._store.clear()
        self.epoch += 1
        self.invalidations += 1
        return cleared

    def __len__(self) -> int:
        return len(self._store)


class AgentLoopBreaker:
    """连续 N 轮无有效新观察时触发恢复熔断（默认 8 轮）。"""

    def __init__(self, *, max_stale_rounds: int = 8) -> None:
        self.max_stale_rounds = max(1, int(max_stale_rounds))
        self._seen: set[str] = set()
        self.consecutive_no_new_obs: int = 0
        self.tripped: bool = False

    def record_observation(self, tool_name: str, payload: Any) -> bool:
        """记录一次观察；返回是否为首次出现的新观察。超限时抛 StaleLoopCircuitError。"""
        fp = hashlib.sha256(f"{tool_name}:{_canonical_json(payload)}".encode("utf-8")).hexdigest()
        is_new = fp not in self._seen
        if is_new:
            self._seen.add(fp)
            self.consecutive_no_new_obs = 0
            return True
        self.consecutive_no_new_obs += 1
        if self.consecutive_no_new_obs >= self.max_stale_rounds:
            self.tripped = True
            raise StaleLoopCircuitError(
                f"连续 {self.consecutive_no_new_obs} 轮工具调用未产生有效新观察（最近工具：{tool_name}），触发恢复熔断"
            )
        return False


class ToolContractRegistry:
    """工具契约注册表：统一管理索引、按需 Schema 加载与读写缓存隔离执行。"""

    def __init__(self) -> None:
        self._tools: dict[str, ToolContract] = {}

    def register(self, contract: ToolContract) -> None:
        self._tools[contract.name] = contract

    def register_many(self, contracts: list[ToolContract]) -> None:
        for c in contracts:
            self.register(c)

    def get(self, name: str) -> ToolContract:
        if name not in self._tools:
            raise KeyError(f"未注册的工具：{name}")
        return self._tools[name]

    def format_prompt_index(self) -> str:
        """生成极简单行工具索引供系统提示词注入，不一次性展开全部 JSON Schema。"""
        lines: list[str] = []
        for c in self._tools.values():
            mode = "readonly" if c.is_readonly else "write/mutating"
            lines.append(f"- {c.name} [{mode}]: {c.summary}")
        return "\n".join(lines)

    def load_schema(self, name: str) -> dict[str, Any]:
        """按需返回单个工具的完整 Schema 与权限契约。"""
        return self.get(name).to_mcp_tool()

    async def execute(
        self,
        name: str,
        args: dict[str, Any],
        handler: Callable[[dict[str, Any]], Any | Awaitable[Any]],
        *,
        cache: ReadonlyToolCache | None = None,
        breaker: AgentLoopBreaker | None = None,
        ttl: float = 60.0,
    ) -> Any:
        contract = self.get(name)
        if cache is not None and contract.is_readonly and contract.deterministic:
            hit, cached_val = cache.get(name, args)
            if hit:
                if breaker is not None:
                    breaker.record_observation(name, cached_val)
                return cached_val

        res = handler(args)
        if inspect.isawaitable(res):
            res = await res

        if cache is not None:
            if contract.invalidates_readonly_cache or not contract.is_readonly:
                cache.invalidate_all()
            elif contract.is_readonly:
                cache.set(name, args, res, ttl=ttl)

        if breaker is not None:
            breaker.record_observation(name, res)
        return res


_GLOBAL_READONLY_TOOL_CACHE = ReadonlyToolCache()


def get_readonly_tool_cache() -> ReadonlyToolCache:
    return _GLOBAL_READONLY_TOOL_CACHE


def invalidate_readonly_tool_cache() -> int:
    """外部业务写入（创建/更新/删除信号、重算指标、保存交易计划等）后强制清空只读工具缓存。"""
    return _GLOBAL_READONLY_TOOL_CACHE.invalidate_all()
