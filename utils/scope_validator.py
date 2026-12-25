"""Validates file operations stay within allowed scope to prevent accidental data loss."""
from pathlib import Path

def is_within_scope(file_path, allowed_scope):
    """Check if file_path is within allowed_scope directory."""
    try:
        file_resolved = Path(file_path).resolve()
        scope_resolved = Path(allowed_scope).resolve()
        return file_resolved.is_relative_to(scope_resolved)
    except (TypeError, ValueError, OSError):
        return False

def validate_operation(file_path, scope, operation_name="operation"):
    """Validate file operation scope. Raises ValueError if out of scope."""
    if not is_within_scope(file_path, scope):
        raise ValueError(f"SECURITY: {operation_name} blocked - '{file_path}' is outside scope '{scope}'")
