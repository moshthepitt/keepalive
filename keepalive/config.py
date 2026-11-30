"""Configuration persistence for KeepAlive (~/.config/keepalive/config.json)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


def default_config_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "keepalive" / "config.json"


@dataclass
class Config:
    start_active: bool = True
    default_sleep: bool = True
    default_screen: bool = True
    notifications: bool = True

    @classmethod
    def load(cls, path: Path | None = None) -> Config:
        cfg_path = path or default_config_path()
        if not cfg_path.exists():
            return cls()
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return cls()
            return cls(
                start_active=bool(raw.get("start_active", True)),
                default_sleep=bool(raw.get("default_sleep", True)),
                default_screen=bool(raw.get("default_screen", True)),
                notifications=bool(raw.get("notifications", True)),
            )
        except (OSError, json.JSONDecodeError, ValueError):
            return cls()

    def save(self, path: Path | None = None) -> None:
        cfg_path = path or default_config_path()
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = cfg_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        tmp_path.replace(cfg_path)
