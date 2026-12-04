"""Structural measurement types; importing these never starts the PalmSens SDK."""

from datetime import datetime
from typing import Any, Protocol


class Measurement(Protocol):
    @property
    def title(self) -> str: ...

    @property
    def timestamp(self) -> str | datetime | None: ...

    @property
    def curves(self) -> Any: ...


class CallbackData(Protocol):
    id: int
    start: int
    x_array: Any
    y_array: Any
