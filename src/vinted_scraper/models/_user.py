# pylint: disable=too-many-instance-attributes
"""Vinted user model."""

from dataclasses import dataclass
from typing import Any

from ._image import VintedImage
from ._json_model import VintedJsonModel


@dataclass
class VintedUser(VintedJsonModel):
    """Represents a Vinted user/seller.

    The first fields come from a search response; the rest come from the full
    profile (:meth:`VintedScraper.get_user` / :meth:`VintedWrapper.get_user`).

    Note:
        Some attributes may be `None` if not present in the API response.
    """

    id: int | None = None
    anon_id: str | None = None
    login: str | None = None
    real_name: str | None = None
    email: str | None = None
    business: bool | None = None
    business_account_id: int | None = None
    business_account: dict[str, Any] | None = None
    profile_url: str | None = None
    share_profile_url: str | None = None
    path: str | None = None
    photo: VintedImage | None = None
    about: str | None = None
    birthday: str | None = None
    country_id: int | None = None
    country_code: str | None = None
    country_iso_code: str | None = None
    country_title: str | None = None
    country_title_local: str | None = None
    city: str | None = None
    city_id: int | None = None
    expose_location: bool | None = None
    default_address: dict[str, Any] | None = None
    locale: str | None = None
    iso_locale_code: str | None = None
    localization: str | None = None
    currency: str | None = None
    item_count: int | None = None
    total_items_count: int | None = None
    given_item_count: int | None = None
    taken_item_count: int | None = None
    followers_count: int | None = None
    following_count: int | None = None
    following_brands_count: int | None = None
    is_favourite: bool | None = None
    hates_you: bool | None = None
    is_hated: bool | None = None
    feedback_count: int | None = None
    feedback_reputation: float | None = None
    positive_feedback_count: int | None = None
    neutral_feedback_count: int | None = None
    negative_feedback_count: int | None = None
    hide_feedback: bool | None = None
    is_online: bool | None = None
    last_loged_on: str | None = None
    last_loged_on_ts: str | None = None
    is_on_holiday: bool | None = None
    account_status: int | None = None
    is_deleted: bool | None = None
    is_account_banned: bool | None = None
    account_ban_date: str | None = None
    action_restriction: str | None = None
    can_view_profile: bool | None = None
    moderator: bool | None = None
    is_catalog_moderator: bool | None = None
    allow_direct_messaging: bool | None = None
    avg_response_time: int | None = None
    msg_template_count: int | None = None
    can_bundle: bool | None = None
    bundle_discount: dict[str, Any] | None = None
    fundraiser: dict[str, Any] | None = None
    updated_on: int | None = None
    verification: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.json_data is not None:
            if "photo" in self.json_data and self.json_data["photo"]:
                self.photo = VintedImage(json_data=self.json_data["photo"])
