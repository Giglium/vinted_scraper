"""Vinted media model."""

from dataclasses import dataclass

from ._json_model import VintedJsonModel


@dataclass
class VintedMedia(VintedJsonModel):
    """Represents a media thumbnail or variant.

    Note:
        Some attributes may be `None` if not present in the API response.
    """

    type: str | None = None
    url: str | None = None
    width: int | None = None
    height: int | None = None
    original_size: str | None = None
