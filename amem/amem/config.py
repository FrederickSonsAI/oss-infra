"""Configuration for agent-memory-substrate.

Loads settings from environment variables (AMEM_*) and optionally from
a simple amem.yaml file (stdlib-only YAML subset parser).
"""

from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Config:
    """Runtime configuration for the memory substrate.

    Attributes:
        db_path: Path to SQLite database file.
        embed_dim: Dimensionality of embedding vectors.
        recency_half_life_sec: Half-life for recency decay (seconds).
        dedup_threshold: Cosine similarity threshold for deduplication.
        default_salience: Default salience for new memories.
        consolidation_interval_sec: Interval between consolidation passes.
        max_recall_results: Maximum number of results for recall queries.
    """
    db_path: str = "~/.amem/memory.db"
    embed_dim: int = 256
    recency_half_life_sec: float = 86400.0  # 24 hours
    dedup_threshold: float = 0.95
    default_salience: float = 0.5
    consolidation_interval_sec: float = 3600.0  # 1 hour
    max_recall_results: int = 10

    # Internal: expanded path (set by load())
    _db_path_expanded: pathlib.Path = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._db_path_expanded = pathlib.Path(self.db_path).expanduser().resolve()

    @property
    def db_path_expanded(self) -> pathlib.Path:
        return self._db_path_expanded


def _parse_simple_yaml(content: str) -> dict[str, Any]:
    """Parse a minimal YAML subset: key: value lines, no nesting.

    Supports strings, ints, floats, booleans. Ignores comments and empty lines.
    """
    result: dict[str, Any] = {}
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()

        # Strip inline comments
        if "#" in val:
            val = val.split("#")[0].strip()

        # Type inference
        if val.lower() in ("true", "false"):
            result[key] = val.lower() == "true"
        else:
            try:
                if "." in val:
                    result[key] = float(val)
                else:
                    result[key] = int(val)
            except ValueError:
                # Strip quotes if present
                if (val.startswith('"') and val.endswith('"')) or \
                   (val.startswith("'") and val.endswith("'")):
                    val = val[1:-1]
                result[key] = val
    return result


def _load_yaml_config(path: pathlib.Path) -> dict[str, Any]:
    """Load config from YAML file if it exists."""
    if not path.exists():
        return {}
    try:
        content = path.read_text(encoding="utf-8")
        return _parse_simple_yaml(content)
    except Exception:
        return {}


def _get_env(key: str, default: Any = None) -> Any:
    """Get environment variable with type conversion."""
    val = os.environ.get(key)
    if val is None:
        return default
    # Try to convert
    if val.lower() in ("true", "false"):
        return val.lower() == "true"
    try:
        if "." in val:
            return float(val)
        return int(val)
    except ValueError:
        return val


def load(config_path: str | pathlib.Path | None = None) -> Config:
    """Load configuration from environment and optional YAML file.

    Priority (highest to lowest):
    1. Environment variables (AMEM_*)
    2. YAML config file (amem.yaml or provided path)
    3. Defaults

    Environment variables:
        AMEM_DB_PATH
        AMEM_EMBED_DIM
        AMEM_RECENCY_HALF_LIFE_SEC
        AMEM_DEDUP_THRESHOLD
        AMEM_DEFAULT_SALIENCE
        AMEM_CONSOLIDATION_INTERVAL_SEC
        AMEM_MAX_RECALL_RESULTS

    Args:
        config_path: Optional path to YAML config file. If None, looks for
                     amem.yaml in current directory and ~/.amem/amem.yaml.

    Returns:
        Config instance with resolved values.
    """
    # Start with defaults
    cfg_dict: dict[str, Any] = {}

    # Load from YAML (lowest priority)
    yaml_paths: list[pathlib.Path] = []
    if config_path:
        yaml_paths.append(pathlib.Path(config_path))
    else:
        yaml_paths.append(pathlib.Path.cwd() / "amem.yaml")
        yaml_paths.append(pathlib.Path.home() / ".amem" / "amem.yaml")

    for yaml_path in yaml_paths:
        yaml_cfg = _load_yaml_config(yaml_path)
        if yaml_cfg:
            cfg_dict.update(yaml_cfg)
            break  # Use first found

    # Override with environment variables (highest priority)
    env_mapping = {
        "AMEM_DB_PATH": "db_path",
        "AMEM_EMBED_DIM": "embed_dim",
        "AMEM_RECENCY_HALF_LIFE_SEC": "recency_half_life_sec",
        "AMEM_DEDUP_THRESHOLD": "dedup_threshold",
        "AMEM_DEFAULT_SALIENCE": "default_salience",
        "AMEM_CONSOLIDATION_INTERVAL_SEC": "consolidation_interval_sec",
        "AMEM_MAX_RECALL_RESULTS": "max_recall_results",
    }

    for env_key, cfg_key in env_mapping.items():
        val = _get_env(env_key)
        if val is not None:
            cfg_dict[cfg_key] = val

    # Filter only known keys to avoid passing unexpected kwargs
    known_keys = {
        "db_path", "embed_dim", "recency_half_life_sec", "dedup_threshold",
        "default_salience", "consolidation_interval_sec", "max_recall_results"
    }
    filtered = {k: v for k, v in cfg_dict.items() if k in known_keys}

    return Config(**filtered)


# Default instance for convenience
DEFAULT_CONFIG = load()
