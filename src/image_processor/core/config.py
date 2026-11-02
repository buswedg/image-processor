import logging
from dataclasses import dataclass
from pathlib import Path

from image_processor.core.utils import read_toml
from image_processor.models import FileConfig

logger = logging.getLogger(__name__)

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]
PROFILES_PATH: Path = PROJECT_ROOT / "profiles.toml"


def _load_file_config() -> FileConfig:
    """Load profiles.toml tolerantly, warning on unknown top-level keys."""
    data = read_toml(PROFILES_PATH, {})
    return FileConfig.from_dict(data)


@dataclass(frozen=True)
class Settings:
    """Runtime settings resolved from profiles.toml (env → file → defaults)."""

    profiles: dict[str, dict[str, object]]

    @classmethod
    def load(cls, file: FileConfig) -> "Settings":
        """Build Settings from a parsed FileConfig."""
        return cls(profiles=file.profiles)


settings: Settings = Settings.load(_load_file_config())
