# pylint: disable=too-many-instance-attributes
"""Vinted item model."""

from dataclasses import dataclass
from typing import Any

from ._brand import VintedBrand
from ._image import VintedImage
from ._json_model import VintedJsonModel
from ._user import VintedUser


def _parse_price(value: Any) -> float | None:
    """Parse a price value from the API response.

    Args:
        value: Price as a dict (with "amount" key), a numeric type, a string,
            or None.

    Returns:
        Parsed float price, or None if the value is not a recognised format
        or cannot be converted to a number.
    """
    try:
        if isinstance(value, dict):
            return float(value["amount"])
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            return float(value)
    except (ValueError, KeyError):
        return None
    return None


def _parse_price_with_currency(
    value: Any,
) -> tuple[float | None, str | None]:
    """Parse a price value and optional currency from the API response.

    Handles the dict format ``{"amount": "9.99", "currency_code": "EUR"}``
    as well as plain numeric/string values (currency will be ``None``).

    Args:
        value: Price as a dict (with "amount" and optionally "currency_code"
            keys), a numeric type, a string, or None.

    Returns:
        Tuple of (price, currency). Either or both may be ``None`` if the
        value cannot be parsed or the currency is not present.
    """
    try:
        if isinstance(value, dict):
            price = float(value["amount"])
            currency = value.get("currency_code")
            return price, currency
        if isinstance(value, (int, float)):
            return float(value), None
        if isinstance(value, str):
            return float(value), None
    except (ValueError, KeyError):
        return None, None
    return None, None


@dataclass
class VintedItem(VintedJsonModel):
    """Represents a Vinted marketplace item with all its attributes.

    Only the fields that can be populated from a search response
    (:meth:`VintedScraper.search`) or the public item page
    (:meth:`VintedScraper.item`) are exposed. The item metadata read from the
    page is limited to ``title``, ``description``, ``url`` and ``image``.

    Note:
        Some attributes may be `None` if not present in the API response.
    """

    id: int | None = None
    title: str | None = None
    description: str | None = None
    currency: str | None = None
    photos: list[VintedImage] | None = None
    price: float | None = None
    conversion: str | None = None
    favourite_count: int | None = None
    is_favourite: bool | None = None
    view_count: int | None = None
    user: VintedUser | None = None
    promoted: bool | None = None
    brand: VintedBrand | None = None
    path: str | None = None
    url: str | None = None
    image: str | None = None
    status: str | None = None
    service_fee: float | None = None
    total_item_price: float | None = None
    is_visible: bool | None = None
    brand_title: str | None = None
    size_title: str | None = None
    content_source: str | None = None
    item_box: dict[str, Any] | None = None
    search_tracking_params: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.json_data is not None:
            if "user" in self.json_data and self.json_data["user"]:
                self.user = VintedUser(json_data=self.json_data["user"])

            if "photo" in self.json_data and self.json_data["photo"]:
                self.photos = [VintedImage(json_data=self.json_data["photo"])]
            if "photos" in self.json_data and self.json_data["photos"]:
                self.photos = [
                    VintedImage(json_data=i) for i in self.json_data["photos"]
                ]

            if "brand_title" in self.json_data and self.json_data["brand_title"]:
                self.brand = VintedBrand()
                self.brand.title = self.json_data["brand_title"]

            self.price, currency = _parse_price_with_currency(
                self.json_data.get("price")
            )
            if currency is not None:
                self.currency = currency

            self.service_fee = _parse_price(self.json_data.get("service_fee"))
            self.total_item_price = _parse_price(self.json_data.get("total_item_price"))
