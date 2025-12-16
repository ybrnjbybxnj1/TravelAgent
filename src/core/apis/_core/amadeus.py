"""Amadeus API repository for flights, hotels, and points of interest.

Uses the official Amadeus Python SDK for API calls.
"""

from datetime import date
from typing import Any

from pydantic import BaseModel
from amadeus import Client, ResponseError

from .base import APIError


class AmadeusSettings(BaseModel):
    api_key: str
    api_secret: str
    base_url: str = "https://test.api.amadeus.com"
    timeout: float = 60.0


class AmadeusError(APIError):
    def __init__(self, message: str, status_code: int | None = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class FlightSegment(BaseModel):
    departure: dict[str, Any]
    arrival: dict[str, Any]
    carrier: str
    flight_number: str
    duration: str


class FlightOffer(BaseModel):
    id: str
    price: str
    currency: str
    segments: list[FlightSegment]
    stops: int


class HotelOffer(BaseModel):
    id: str
    name: str
    price: str
    currency: str
    check_in: str
    check_out: str
    rating: float | None = None


class PointOfInterest(BaseModel):
    id: str
    name: str
    category: str
    latitude: float
    longitude: float
    rank: int | None = None


def _get_client(settings: AmadeusSettings) -> Client:
    """Create Amadeus SDK client from settings."""
    hostname = "test" if "test.api.amadeus.com" in settings.base_url else "production"
    return Client(
        client_id=settings.api_key,
        client_secret=settings.api_secret,
        hostname=hostname
    )


async def get_token(settings: AmadeusSettings) -> str:
    """Obtain OAuth2 access token.

    Note: This is provided for compatibility but not needed when using the SDK.
    The SDK handles token management internally.
    """
    # The SDK handles token management internally
    # This function is kept for API compatibility
    client = _get_client(settings)
    # Force token fetch by making a simple request
    try:
        client.reference_data.urls.checkin_links.get(airlineCode='BA')
        return "sdk_managed_token"
    except ResponseError as e:
        raise AmadeusError(
            f"Failed to obtain token: {e.response.body}",
            status_code=e.response.status_code,
        )


async def search_flights(
    settings: AmadeusSettings,
    origin: str,
    destination: str,
    departure_date: str | date,
    return_date: str | date | None = None,
    adults: int = 1,
    travel_class: str = "ECONOMY",
    currency: str = "USD",
    max_results: int = 10,
) -> list[FlightOffer]:
    """Search for flight offers using Amadeus SDK."""
    client = _get_client(settings)

    if isinstance(departure_date, date):
        departure_date = departure_date.isoformat()
    if isinstance(return_date, date):
        return_date = return_date.isoformat()

    try:
        # Build parameters
        params = {
            "originLocationCode": origin,
            "destinationLocationCode": destination,
            "departureDate": departure_date,
            "adults": adults,
            "currencyCode": currency,
            "max": max_results,
        }

        if travel_class:
            params["travelClass"] = travel_class
        if return_date:
            params["returnDate"] = return_date

        response = client.shopping.flight_offers_search.get(**params)
        data = response.data

        offers = []
        for offer_data in data:
            segments = []
            stops = 0

            for itinerary in offer_data.get("itineraries", []):
                for segment in itinerary.get("segments", []):
                    segments.append(
                        FlightSegment(
                            departure=segment.get("departure", {}),
                            arrival=segment.get("arrival", {}),
                            carrier=segment.get("carrierCode", ""),
                            flight_number=segment.get("number", ""),
                            duration=segment.get("duration", ""),
                        )
                    )
                stops += len(itinerary.get("segments", [])) - 1

            price_data = offer_data.get("price", {})
            offers.append(
                FlightOffer(
                    id=offer_data.get("id", ""),
                    price=price_data.get("total", "0"),
                    currency=price_data.get("currency", currency),
                    segments=segments,
                    stops=max(0, stops),
                )
            )

        return offers

    except ResponseError as e:
        error_body = e.response.body if hasattr(e.response, 'body') else str(e)
        raise AmadeusError(
            f"Flight search failed: {error_body}",
            status_code=e.response.status_code if hasattr(e.response, 'status_code') else None,
        )
    except Exception as e:
        raise AmadeusError(f"Flight search failed: {str(e)}")


async def search_hotels(
    settings: AmadeusSettings,
    city_code: str,
    check_in: str | date,
    check_out: str | date,
    adults: int = 2,
    rooms: int = 1,
    currency: str = "USD",
    max_results: int = 10,
) -> list[HotelOffer]:
    """Search for hotel offers in a city using Amadeus SDK."""
    client = _get_client(settings)

    if isinstance(check_in, date):
        check_in = check_in.isoformat()
    if isinstance(check_out, date):
        check_out = check_out.isoformat()

    try:
        # Step 1: Get hotel IDs by city
        hotel_response = client.reference_data.locations.hotels.by_city.get(
            cityCode=city_code
        )
        hotel_ids = [h.get("hotelId") for h in hotel_response.data][:max_results]

        if not hotel_ids:
            return []

        # Step 2: Get hotel offers (max 50 hotels per request)
        offers_response = client.shopping.hotel_offers_search.get(
            hotelIds=",".join(hotel_ids[:50]),
            checkInDate=check_in,
            checkOutDate=check_out,
            adults=adults,
            roomQuantity=rooms,
            currency=currency,
        )

        hotels = []
        for hotel in offers_response.data:
            hotel_info = hotel.get("hotel", {})
            offers_list = hotel.get("offers", [])

            if offers_list:
                offer = offers_list[0]
                price_data = offer.get("price", {})

                hotels.append(
                    HotelOffer(
                        id=hotel.get("hotelId", ""),
                        name=hotel_info.get("name", ""),
                        price=price_data.get("total", "0"),
                        currency=price_data.get("currency", currency),
                        check_in=check_in,
                        check_out=check_out,
                        rating=hotel_info.get("rating"),
                    )
                )

        return hotels[:max_results]

    except ResponseError as e:
        error_body = e.response.body if hasattr(e.response, 'body') else str(e)
        raise AmadeusError(
            f"Hotel search failed: {error_body}",
            status_code=e.response.status_code if hasattr(e.response, 'status_code') else None,
        )
    except Exception as e:
        raise AmadeusError(f"Hotel search failed: {str(e)}")


async def search_pois(
    settings: AmadeusSettings,
    latitude: float,
    longitude: float,
    radius: int = 20,
    categories: list[str] | None = None,
    max_results: int = 20,
) -> list[PointOfInterest]:
    """Search for points of interest by location.

    NOTE: This API has been deprecated by Amadeus (returns 410 Gone).
    """
    raise AmadeusError(
        "The Amadeus Points of Interest API has been deprecated (410 Gone). "
        "Please use an alternative service like Google Places or TripAdvisor.",
        status_code=410
    )
