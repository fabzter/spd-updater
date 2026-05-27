"""Installer abstract base class."""

from abc import ABC, abstractmethod
from pathlib import Path
from spd_updater.github_api import Release


class Installer(ABC):
    """Abstract base class for platform-specific SPD installers."""

    @abstractmethod
    def install(self, release: Release) -> Path:
        """Install the given release. Returns the install path."""
        ...

    @abstractmethod
    def uninstall(self, install_path: Path) -> None:
        """Remove an installation at the given path."""
        ...
