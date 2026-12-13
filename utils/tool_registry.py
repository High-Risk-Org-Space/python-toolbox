"""Explicit tool registry for Python Toolbox GUI discovery."""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Callable, Dict, Optional


@dataclass(frozen=True)
class ToolSpec:
    """Metadata describing a registered toolbox utility."""

    name: str
    category: str
    description: str
    label: Optional[str] = None
    file_path: str = ""
    main_function: Optional[Callable] = None
    function_obj_name: str = ""


TOOL_REGISTRY: Dict[str, ToolSpec] = {}


def register_tool(
    name: str,
    category: str = "Other",
    description: str = "",
    label: Optional[str] = None,
) -> Callable[[Callable], Callable]:
    """Decorator that registers a function as a discoverable GUI tool."""

    def decorator(func: Callable) -> Callable:
        doc = description or (inspect.getdoc(func) or "").splitlines()[0] if inspect.getdoc(func) else description
        TOOL_REGISTRY[name] = ToolSpec(
            name=name,
            category=category,
            description=doc or "No description available.",
            label=label,
            file_path=inspect.getsourcefile(func) or "",
            main_function=func,
            function_obj_name=func.__name__,
        )
        return func

    return decorator
