# pylint: disable=too-many-instance-attributes
"""Vinted image model."""

from dataclasses import dataclass
from typing import Any

from ._high_resolution import VintedHighResolution
from ._json_model import VintedJsonModel
from ._media import VintedMedia


@dataclass
class VintedImage(VintedJsonModel):
    """Represents an image associated with a Vinted item.

    Note:
        Some attributes may be `None` if not present in the API response.
    """

    id: int | None = None
    image_no: int | None = None
    width: int | None = None
    height: int | None = None
    temp_uuid: str | None = None
    url: str | None = None
    dominant_color: str | None = None
    dominant_color_opaque: str | None = None
    thumbnails: list[VintedMedia] | None = None
    is_main: bool | None = None
    is_suspicious: bool | None = None
    orientation: str | None = None
    high_resolution: VintedHighResolution | None = None
    full_size_url: str | None = None
    is_hidden: bool | None = None
    extra: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.json_data is not None:
            if (
                "high_resolution" in self.json_data
                and self.json_data["high_resolution"]
            ):
                self.high_resolution = VintedHighResolution(
                    json_data=self.json_data["high_resolution"]
                )
            if "thumbnails" in self.json_data and self.json_data["thumbnails"]:
                self.thumbnails = [
                    VintedMedia(json_data=media)
                    for media in self.json_data["thumbnails"]
                ]
