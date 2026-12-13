"""Persistent per-tool GUI configuration and previous-run state manager."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from utils import global_variables as gv


class ToolStateManager:
    """Loads, saves, and resets per-tool GUI settings in a local JSON file."""

    DEFAULT_FILENAME = ".toolbox_state.json"

    def __init__(self, state_path: Optional[str] = None):
        self.state_path = Path(
            state_path or os.path.join(gv.ROOT_DIR, self.DEFAULT_FILENAME)
        )

    def _read_all(self) -> Dict[str, Dict[str, Any]]:
        if not self.state_path.exists():
            return {}
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {
                    str(k): v for k, v in data.items() if isinstance(v, dict)
                }
        except Exception as exc:
            logging.warning("Failed to read tool state from %s: %s", self.state_path, exc)
        return {}

    def _write_all(self, data: Dict[str, Dict[str, Any]]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            prefix=".toolbox_state_", suffix=".tmp", dir=str(self.state_path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, sort_keys=True)
            os.replace(tmp_path, self.state_path)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            raise

    def load_tool_state(self, tool_name: str) -> Dict[str, Any]:
        """Return saved state dict for a tool, or empty dict if none saved."""
        return dict(self._read_all().get(tool_name, {}))

    def save_tool_state(self, tool_name: str, state: Dict[str, Any]) -> None:
        """Persist state dict for a tool."""
        if not tool_name:
            return
        all_state = self._read_all()
        all_state[tool_name] = dict(state)
        self._write_all(all_state)

    def reset_tool_state(self, tool_name: str) -> None:
        """Delete saved state for a single tool."""
        if not tool_name:
            return
        all_state = self._read_all()
        if tool_name in all_state:
            del all_state[tool_name]
            self._write_all(all_state)
