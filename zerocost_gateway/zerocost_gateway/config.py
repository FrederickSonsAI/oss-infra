"""Configuration loader for zgw gateway.

Reads from environment variables (ZGW_*) and optional zgw.yaml.
Parses a minimal YAML subset using stdlib only.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ProviderConfig:
    """Configuration for a single provider."""
    name: str
    enabled: bool = True
    cost_rank: int = 0
    api_key: str | None = None
    base_url: str | None = None
    models: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Config:
    """Gateway configuration."""
    providers: list[ProviderConfig] = field(default_factory=list)
    host: str = "0.0.0.0"
    port: int = 8080
    default_model: str | None = None
    request_timeout: int = 60
    max_retries: int = 2
    log_level: str = "INFO"
    extra: dict[str, Any] = field(default_factory=dict)

    def enabled_providers(self) -> list[ProviderConfig]:
        """Return enabled providers sorted by cost_rank (cheapest first)."""
        return sorted(
            [p for p in self.providers if p.enabled],
            key=lambda p: p.cost_rank
        )

    def get_provider(self, name: str) -> ProviderConfig | None:
        """Get provider config by name."""
        for p in self.providers:
            if p.name == name:
                return p
        return None


def _parse_yaml_simple(content: str) -> dict[str, Any]:
    """Parse a minimal YAML subset: key: value, nested 2-space indented blocks, lists with -."""
    result: dict[str, Any] = {}
    lines = content.splitlines()
    i = 0

    def parse_value(v: str) -> Any:
        v = v.strip()
        # Remove inline comments
        if '#' in v:
            v = v.split('#')[0].strip()
        # Booleans
        if v.lower() in ('true', 'yes', 'on'):
            return True
        if v.lower() in ('false', 'no', 'off'):
            return False
        # Null
        if v.lower() in ('null', '~', ''):
            return None
        # Numbers
        try:
            if '.' in v:
                return float(v)
            return int(v)
        except ValueError:
            pass
        # Strings (strip quotes)
        if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
            return v[1:-1]
        return v

    def parse_block(start_idx: int, base_indent: int) -> tuple[Any, int]:
        """Parse a block starting at start_idx, return (value, next_index)."""
        nonlocal lines
        first_line = lines[start_idx]
        # Check if it's a list
        if first_line.lstrip().startswith('- '):
            items = []
            idx = start_idx
            while idx < len(lines):
                line = lines[idx]
                if not line.strip() or line.strip().startswith('#'):
                    idx += 1
                    continue
                indent = len(line) - len(line.lstrip())
                if indent < base_indent:
                    break
                if indent == base_indent and line.lstrip().startswith('- '):
                    item_content = line[indent + 2:].strip()
                    if ':' in item_content and not item_content.strip().startswith('-'):
                        # Nested mapping in list item
                        item_dict, next_idx = parse_mapping(idx, base_indent + 2)
                        items.append(item_dict)
                        idx = next_idx
                    else:
                        items.append(parse_value(item_content))
                        idx += 1
                else:
                    break
            return items, idx
        else:
            # Mapping
            return parse_mapping(start_idx, base_indent)

    def parse_mapping(start_idx: int, base_indent: int) -> tuple[dict[str, Any], int]:
        mapping: dict[str, Any] = {}
        idx = start_idx
        while idx < len(lines):
            line = lines[idx]
            if not line.strip() or line.strip().startswith('#'):
                idx += 1
                continue
            indent = len(line) - len(line.lstrip())
            if indent < base_indent:
                break
            if indent > base_indent:
                # Should not happen at this level
                idx += 1
                continue
            # Parse key: value
            match = re.match(r'^(\s*)([^:]+?)\s*:\s*(.*)$', line)
            if not match:
                idx += 1
                continue
            _, key, value = match.groups()
            key = key.strip()
            value = value.strip()
            if value == '' or value == '|' or value == '>':
                # Multi-line or nested block
                idx += 1
                if idx < len(lines):
                    next_indent = len(lines[idx]) - len(lines[idx].lstrip())
                    if next_indent > base_indent:
                        parsed_value, idx = parse_block(idx, next_indent)
                        mapping[key] = parsed_value
                    else:
                        mapping[key] = None
                else:
                    mapping[key] = None
            else:
                mapping[key] = parse_value(value)
                idx += 1
        return mapping, idx

    # Start parsing at root (indent 0)
    parsed, _ = parse_mapping(0, 0)
    return parsed


def _load_yaml_file(path: Path) -> dict[str, Any]:
    """Load and parse YAML file."""
    if not path.exists():
        return {}
    content = path.read_text(encoding='utf-8')
    return _parse_yaml_simple(content)


def _get_env(key: str, default: Any = None) -> Any:
    """Get environment variable with ZGW_ prefix."""
    return os.environ.get(f"ZGW_{key}", default)


def _env_to_bool(value: str | None) -> bool:
    if value is None:
        return False
    return value.lower() in ('1', 'true', 'yes', 'on')


def _env_to_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def load(config_path: str | Path | None = None) -> Config:
    """Load configuration from env vars and optional YAML file.

    Priority: YAML file < Environment variables (env vars override YAML).

    Args:
        config_path: Path to zgw.yaml. If None, searches in cwd and /etc/zgw/.

    Returns:
        Config object with merged settings.
    """
    # Default config
    config = Config()

    # Determine config file path
    if config_path is None:
        for candidate in [Path.cwd() / "zgw.yaml", Path("/etc/zgw/zgw.yaml")]:
            if candidate.exists():
                config_path = candidate
                break

    # Load YAML if exists
    yaml_data: dict[str, Any] = {}
    if config_path:
        yaml_data = _load_yaml_file(Path(config_path))

    # --- Apply YAML first ---
    if 'host' in yaml_data:
        config.host = str(yaml_data['host'])
    if 'port' in yaml_data:
        config.port = int(yaml_data['port'])
    if 'default_model' in yaml_data:
        config.default_model = str(yaml_data['default_model']) if yaml_data['default_model'] else None
    if 'request_timeout' in yaml_data:
        config.request_timeout = int(yaml_data['request_timeout'])
    if 'max_retries' in yaml_data:
        config.max_retries = int(yaml_data['max_retries'])
    if 'log_level' in yaml_data:
        config.log_level = str(yaml_data['log_level'])
    if 'extra' in yaml_data and isinstance(yaml_data['extra'], dict):
        config.extra.update(yaml_data['extra'])

    # Providers from YAML
    if 'providers' in yaml_data and isinstance(yaml_data['providers'], list):
        for pdata in yaml_data['providers']:
            if not isinstance(pdata, dict):
                continue
            name = str(pdata.get('name', ''))
            if not name:
                continue
            provider = ProviderConfig(
                name=name,
                enabled=_env_to_bool(str(pdata.get('enabled', True))),
                cost_rank=int(pdata.get('cost_rank', 0)),
                api_key=pdata.get('api_key'),
                base_url=pdata.get('base_url'),
                models=[str(m) for m in pdata.get('models', [])] if pdata.get('models') else [],
                extra={k: v for k, v in pdata.items() if k not in
                       ('name', 'enabled', 'cost_rank', 'api_key', 'base_url', 'models')}
            )
            config.providers.append(provider)

    # --- Override with environment variables ---
    # Server settings
    if host := _get_env("HOST"):
        config.host = host
    if port := _get_env("PORT"):
        config.port = _env_to_int(port, config.port)
    if model := _get_env("DEFAULT_MODEL"):
        config.default_model = model
    if timeout := _get_env("REQUEST_TIMEOUT"):
        config.request_timeout = _env_to_int(timeout, config.request_timeout)
    if retries := _get_env("MAX_RETRIES"):
        config.max_retries = _env_to_int(retries, config.max_retries)
    if log_level := _get_env("LOG_LEVEL"):
        config.log_level = log_level

    # Providers from env: ZGW_PROVIDER_<NAME>_<FIELD>
    # Also support ZGW_PROVIDERS comma-separated list for enabled providers order
    env_providers_order: list[str] = []
    if providers_list := _get_env("PROVIDERS"):
        env_providers_order = [p.strip() for p in providers_list.split(',') if p.strip()]

    # Scan all ZGW_PROVIDER_* env vars
    provider_env_data: dict[str, dict[str, Any]] = {}
    for key, value in os.environ.items():
        if not key.startswith("ZGW_PROVIDER_"):
            continue
        # Format: ZGW_PROVIDER_<NAME>_<FIELD>
        parts = key[len("ZGW_PROVIDER_"):].split('_', 1)
        if len(parts) != 2:
            continue
        pname, pfield = parts
        pname = pname.lower()
        if pname not in provider_env_data:
            provider_env_data[pname] = {}
        provider_env_data[pname][pfield.lower()] = value

    # Apply/env-override providers
    for pname, pfields in provider_env_data.items():
        # Find existing provider or create new
        provider = config.get_provider(pname)
        if provider is None:
            provider = ProviderConfig(name=pname)
            config.providers.append(provider)

        if 'enabled' in pfields:
            provider.enabled = _env_to_bool(pfields['enabled'])
        if 'cost_rank' in pfields:
            provider.cost_rank = _env_to_int(pfields['cost_rank'], provider.cost_rank)
        if 'api_key' in pfields:
            provider.api_key = pfields['api_key']
        if 'base_url' in pfields:
            provider.base_url = pfields['base_url']
        if 'models' in pfields:
            provider.models = [m.strip() for m in pfields['models'].split(',') if m.strip()]

    # Reorder providers based on ZGW_PROVIDERS env var if specified
    if env_providers_order:
        # Create a mapping for quick lookup
        provider_map = {p.name.lower(): p for p in config.providers}
        new_order = []
        for name in env_providers_order:
            if name.lower() in provider_map:
                new_order.append(provider_map[name.lower()])
        # Append any providers not in the explicit list
        for p in config.providers:
            if p.name.lower() not in [n.lower() for n in env_providers_order]:
                new_order.append(p)
        config.providers = new_order

    # If no providers configured at all, add some sensible defaults (disabled)
    if not config.providers:
        config.providers = [
            ProviderConfig(name="openai", enabled=False, cost_rank=10, api_key=os.environ.get("OPENAI_API_KEY")),
            ProviderConfig(name="anthropic", enabled=False, cost_rank=10, api_key=os.environ.get("ANTHROPIC_API_KEY")),
            ProviderConfig(name="groq", enabled=False, cost_rank=0, api_key=os.environ.get("GROQ_API_KEY")),
            ProviderConfig(name="ollama", enabled=False, cost_rank=0, base_url="http://localhost:11434"),
        ]

    return config


# Back-compat / facade alias: server.py imports `load_config`.
load_config = load

__all__ = ["Config", "ProviderConfig", "load", "load_config"]
