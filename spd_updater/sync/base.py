"""Cloud sync provider abstract base class."""

from abc import ABC, abstractmethod
from pathlib import Path


class CloudProvider(ABC):
    """Abstract base class for cloud save sync providers."""

    @abstractmethod
    def setup(self, credentials_path: Path) -> None:
        """Configure the provider with OAuth credentials."""
        ...

    @abstractmethod
    def push(self) -> None:
        """Upload local saves to cloud storage."""
        ...

    @abstractmethod
    def pull(self) -> None:
        """Download saves from cloud storage to local."""
        ...

    @abstractmethod
    def status(self) -> dict:
        """Return provider status information."""
        ...
