"""Base notifier interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterable

from ..models import Paper


class BaseNotifier(ABC):
    """Abstract base class for notification channels."""

    name: str = "base"

    @abstractmethod
    def notify(self, papers: Iterable[Paper]) -> None:
        """Send paper notifications."""
        ...

    @abstractmethod
    def notify_no_match(self) -> None:
        """Send a 'no papers matched' notification."""
        ...

    @abstractmethod
    def test(self) -> None:
        """Send a test notification to verify configuration."""
        ...
