"""Phase 7 — Requirements Engineering and Document Generation package."""
from typing import Any

def safe_attr(obj: Any, attr: str, default: Any = None) -> Any:
    """Safely get an attribute or dict key with a fallback default."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(attr, default)
    return getattr(obj, attr, default)
