from abc import ABC, abstractmethod
from typing import Any


class BaseModule(ABC):
    """Abstract base class defining the contract for all image processing modules."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}

    @abstractmethod
    def process(self, image: Any) -> Any:
        """
        Execute the module logic on the given PIL Image.
        Args:
            image: The input image to be processed.
        Returns:
            An Image.Image, a dict of metadata/coordinates, or None.
        """
        pass
