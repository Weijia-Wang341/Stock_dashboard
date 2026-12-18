from __future__ import annotations

import functools
import threading
import time
from typing import Any, Callable

_REGISTRY: list["TTLCache"] = []


class TTLCache:
    """Small in-process TTL cache. Stands in for Streamlit's st.cache_data(ttl=...)."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self._store: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        _REGISTRY.append(self)

    def get(self, key: Any) -> tuple[bool, Any]:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return False, None
            expires_at, value = entry
            if time.monotonic() >= expires_at:
                del self._store[key]
                return False, None
            return True, value

    def set(self, key: Any, value: Any) -> None:
        with self._lock:
            self._store[key] = (time.monotonic() + self.seconds, value)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


def ttl_cache(seconds: float) -> Callable:
    """Decorator that caches a function's return value per-args for `seconds`."""

    def decorator(func: Callable) -> Callable:
        cache = TTLCache(seconds)

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            hit, value = cache.get(key)
            if hit:
                return value
            value = func(*args, **kwargs)
            cache.set(key, value)
            return value

        wrapper.cache = cache
        return wrapper

    return decorator


def clear_all_caches() -> None:
    for cache in _REGISTRY:
        cache.clear()
