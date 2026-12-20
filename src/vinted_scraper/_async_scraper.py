# jscpd:ignore-start
"""Async Vinted scraper with typed model support."""

import logging
from dataclasses import dataclass
from typing import Any

from ._async_wrapper import AsyncVintedWrapper
from .models import OgField, VintedItem, VintedJsonModel, VintedUser

_log = logging.getLogger(__name__)


@dataclass
class AsyncVintedScraper(AsyncVintedWrapper):
    """Asynchronous Vinted scraper with typed model support.

    Returns structured VintedItem objects instead of raw JSON dictionaries.
    Inherits all functionality from AsyncVintedWrapper.

    Example:
        See https://github.com/Giglium/vinted_scraper/blob/main/examples/async_scraper.py
    """

    async def search(self, params: dict[str, Any] | None = None) -> list[VintedItem]:
        """Search for items on Vinted asynchronously.

        Args:
            params: Query parameters for the search. Common parameters:
                - search_text: Search query
                - page: Page number
                - per_page: Items per page
                - price_from: Minimum price
                - price_to: Maximum price
                - order: Sort order
                - attribute_ids[catalog]: Category IDs (comma-separated;
                - attribute_ids[status]: Condition IDs (comma-separated;
                - attribute_ids[brand]: Brand IDs (comma-separated;
                - attribute_ids[size]: Size IDs (comma-separated;

        Returns:
            List of VintedItem objects representing search results.
        """
        response = await super().search(params)
        return [VintedItem(json_data=item) for item in response["items"]]

    async def item(self, item_id: str, fields: list[str] | None = None) -> VintedItem:
        """Read item metadata from the public item page (HTML), asynchronously.

        The JSON item endpoint is blocked by the anti-bot protection and returns
        ``403`` (see https://github.com/Giglium/vinted_scraper/issues/59), so the
        data is read from the public item page instead. Only the fields exposed
        by the page's OpenGraph tags are populated (``title``, ``description``,
        ``url``, ``image``).

        Args:
            item_id: The unique identifier of the item.
            fields: List of ``OgField`` values to extract. Defaults to all
                fields (``[OgField.TITLE, OgField.DESCRIPTION, OgField.URL,
                OgField.IMAGE]``).

        Returns:
            A VintedItem built from the page metadata. Always contains ``id``.

        Raises:
            VintedHTTPError: If the item page cannot be fetched (non-200 status).
            VintedNetworkError: If the request fails without a response.
        """
        data = await super().item(item_id, fields)
        return VintedItem(json_data=data)

    async def get_user(self, user_id: int | str) -> VintedUser:
        """Read a user's profile.

        Args:
            user_id: The unique identifier of the user.

        Returns:
            VintedUser built from the profile.
        """
        return VintedUser(json_data=(await super().get_user(user_id))["user"])

    async def enrich(self, item: VintedItem) -> VintedItem:
        """Enrich an existing VintedItem with description from the item page.

        Fetches the ``og:description`` from the public item page and populates
        the item's ``description`` attribute. Useful for enriching items
        obtained from search results (which lack a full description).

        Args:
            item: A VintedItem to enrich (must have a valid ``id``).

        Returns:
            The same VintedItem instance with ``description`` populated.

        Raises:
            VintedHTTPError: If the item page cannot be fetched (non-200 status).
            VintedNetworkError: If the request fails without a response.
        """
        data = await super().item(str(item.id), [OgField.DESCRIPTION])
        if OgField.DESCRIPTION in data:
            item.description = data[OgField.DESCRIPTION]
        return item

    async def curl(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        *,
        api_endpoint: bool = False,
        _retries: int = 0,
    ) -> VintedJsonModel:
        """Send an async HTTP GET request to a relative Vinted API endpoint.

        Args:
            endpoint: The relative API endpoint path (e.g., "/api/v2/users/x").
            params: Optional query parameters.
            api_endpoint: Route the request to the ``api.`` host instead of the
                site host.

        Returns:
            VintedJsonModel containing the JSON response.

        Raises:
            VintedHTTPError: If the request returns a non-200 status code.
            VintedNetworkError: If the request fails without a response.
        """
        response = await super().curl(
            endpoint, params, api_endpoint=api_endpoint, _retries=_retries
        )
        return VintedJsonModel(json_data=response)


# jscpd:ignore-end
