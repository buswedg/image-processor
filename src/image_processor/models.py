from dataclasses import dataclass, field
from typing import Any, TypedDict

# --- Config ---


def _as_profiles(value: Any) -> dict[str, dict[str, Any]]:
    """Coerce the profiles table to dict-of-dicts, dropping non-table entries."""
    if not isinstance(value, dict):
        return {}
    return {str(key): entry for key, entry in value.items() if isinstance(entry, dict)}


@dataclass(frozen=True)
class FileConfig:
    """Shape of profiles.toml — one field per documented key."""

    profiles: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "FileConfig":
        """Build a FileConfig from raw TOML data, coercing values tolerantly."""
        return cls(profiles=_as_profiles(data))


class OutputConfig(TypedDict, total=False):
    """Output formatting options for a processing variant."""

    format: str
    quality: int
    convert: str
    size_mb: float
    optimize: bool
    naming: str


class GeometryConfig(TypedDict, total=False):
    """Geometry (resize/crop/pad) options for a processing variant."""

    size: list[int]
    max_dim: list[int]
    crop_mode: str
    trim: bool
    aspect: str | float
    rotate: int
    flip: str
    bg_color: str
    padding: list[int]
    resample: str


class VariantConfig(TypedDict, total=False):
    """A single processing variant from profiles.toml."""

    output: OutputConfig
    geometry: GeometryConfig
    color: dict[str, Any]
    filters: dict[str, Any]
    metadata: dict[str, Any]
    modules: dict[str, Any]


ProfilesFile = dict[str, VariantConfig]
