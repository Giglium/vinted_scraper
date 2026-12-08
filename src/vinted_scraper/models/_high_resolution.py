"""Vinted high resolution image model."""

from dataclasses import dataclass

from ._json_model import VintedJsonModel


@dataclass
class VintedHighResolution(VintedJsonModel):
    """Represents high resolution image metadata.

    Note:
        Some attributes may be `None` if not present in the API response.
    """

    id: str | None = None
    timestamp: int | None = None
    orientation: str | None = None
