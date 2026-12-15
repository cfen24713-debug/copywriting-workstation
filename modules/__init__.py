"""Core processing modules.

Exports are loaded lazily so lightweight helpers such as
``modules.atomic_json`` and ``modules.security`` can be imported by
``config``/tests without importing every LLM/media dependency (and without a
circular import through ``config``).
"""

from importlib import import_module
from typing import Any

_EXPORTS = {
    "ImageAnalyzer": ".image_analyzer",
    "CopyGenerator": ".copy_generator",
    "PlatformAdapter": ".platform_adapter",
    "CopyOptimizer": ".optimizer",
    "StoryboardGenerator": ".storyboard",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module_name, __name__), name)
    globals()[name] = value
    return value
