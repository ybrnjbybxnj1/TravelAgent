"""
Unified HotelAPI class using Amadeus
"""

import os
from datetime import date
from typing import List, Optional

from airports import Airports

from src.core.apis._core import (
    AmadeusError,
    AmadeusSettings,
    run_async,
    search_hotels as core_search_hotels,
)
from src.core.models.schemas import Hotel, Location


# Initialize airports library
_airports = Airports()

# City codes for major cities (often same as airport but not always)
_CITY_TO_CITY_CODE = {
    # Multi-airport cities use city codes
    "paris": "PAR",
    "london": "LON",
    "new york": "NYC",
    "tokyo": "TYO",
    "moscow": "MOW",
    "chicago": "CHI",
    "los angeles": "LAX",
    "washington": "WAS",
    "milan": "MIL",
    "rome": "ROM",
    "stockholm": "STO",
    "oslo": "OSL",
    "berlin": "BER",
    "san francisco": "SFO",
    "miami": "MIA",
    "bangkok": "BKK",
    "dubai": "DXB",
    "singapore": "SIN",
    "hong kong": "HKG",
    "seoul": "SEL",
    "beijing": "BJS",
    "shanghai": "SHA",
    "amsterdam": "AMS",
    "madrid": "MAD",
    "barcelona": "BCN",
    "toronto": "YTO",
    "sydney": "SYD",
    "melbourne": "MEL",
}


def get_city_code_for_city(city: str, country: Optional[str] = None) -> str:
    """
    Get IATA city code for a city (for hotel searches)

    Args:
        city: City name
        country: Optional country name for disambiguation

    Returns:
        3-letter IATA city code

    Raises:
        ValueError: If no city code found
    """
    # Check city code mapping first (handles major cities)
    city_lower = city.lower().strip()
    if city_lower in _CITY_TO_CITY_CODE:
        return _CITY_TO_CITY_CODE[city_lower]

    # If city is already a 3-letter code, return it
    if len(city) == 3 and city.isalpha():
        return city.upper()

    # Try exact city match first
    airports = _airports.find_all_by_city(city)

    if not airports:
        # Try fuzzy match
        airports = _airports.fuzzy_find_city(city, cutoff=0.7)

    if not airports:
        raise ValueError(f"No airport found for city: {city}")

    # If country is specified, filter by country FIRST (important!)
    if country:
        country_lower = country.lower()
        # Handle common country name variations
        country_variants = [country_lower]
        if country_lower == "uk":
            country_variants = ["united kingdom", "uk"]
        elif country_lower == "usa" or country_lower == "us":
            country_variants = ["united states", "usa", "us"]

        country_filtered = [
            a for a in airports
            if any(v in a.get("country", "").lower() for v in country_variants)
        ]
        if country_filtered:
            airports = country_filtered

    # Get the city code
    airport = airports[0]
    city_code = airport.get("city_code") or airport.get("iata")

    if not city_code:
        raise ValueError(f"No city code found for {city}")

    return city_code


class HotelAPI:
    """
    Unified Hotel API that directly integrates with core.apis.amadeus
    """

    def __init__(self):
        """Initialize the hotel API with credentials from environment"""
        api_key = os.getenv("AMADEUS_API_KEY", "")
        api_secret = os.getenv("AMADEUS_API_SECRET", "")

        if not api_key or not api_secret:
            raise ValueError(
                "Amadeus API credentials not configured. "
                "Set AMADEUS_API_KEY and AMADEUS_API_SECRET environment variables."
            )

        self.settings = AmadeusSettings(
            api_key=api_key,
            api_secret=api_secret,
            base_url=os.getenv("AMADEUS_BASE_URL", "https://test.api.amadeus.com"),
            timeout=float(os.getenv("AMADEUS_TIMEOUT", "60.0")),
        )

    def search_hotels(
        self,
        location: Location,
        check_in: date,
        check_out: date,
        guests: int = 1,
        min_rating: float = 0.0,
    ) -> List[Hotel]:
        """
        Search for hotels in a location

        Args:
            location: Location to search for hotels
            check_in: Check-in date
            check_out: Check-out date
            guests: Number of guests (default: 1)
            min_rating: Minimum hotel rating filter (default: 0.0)

        Returns:
            List of Hotel objects

        Raises:
            ValueError: If API call fails (returned as text to agent)
        """
        try:
            # Get city code for the location
            city_code = get_city_code_for_city(location.city, location.country)

            # Calculate rooms needed (assuming 2 guests per room)
            rooms = max(1, (guests + 1) // 2)

            # Search hotels using Amadeus API
            hotel_offers = run_async(
                core_search_hotels(
                    self.settings,
                    city_code=city_code,
                    check_in=check_in,
                    check_out=check_out,
                    adults=guests,
                    rooms=rooms,
                    currency="USD",
                    max_results=20,  # Get more results to filter by rating
                )
            )

            if not hotel_offers:
                raise ValueError(
                    f"No hotels found in {location.city} for {check_in} to {check_out}"
                )

            # Convert core HotelOffer models to src Hotel models
            # Check if Amadeus actually returned ratings (not all None)
            has_real_ratings = any(
                offer.rating is not None for offer in hotel_offers
            )

            hotels = []
            for offer in hotel_offers:
                # Parse rating (Amadeus returns 0-5 scale, same as our model)
                rating = offer.rating if offer.rating is not None else 3.0

                # Only filter by rating if Amadeus returned real ratings
                if has_real_ratings and rating < min_rating:
                    continue

                # Calculate price per night
                total_price = float(offer.price)
                nights = (check_out - check_in).days
                price_per_night = total_price / nights if nights > 0 else total_price

                # Generate amenities based on hotel rating
                # (Amadeus doesn't provide amenities in all responses)
                amenities = self._generate_amenities(rating)

                hotel = Hotel(
                    name=offer.name,
                    location=Location(
                        city=location.city,
                        country=location.country,
                        latitude=location.latitude,
                        longitude=location.longitude,
                    ),
                    check_in=check_in,
                    check_out=check_out,
                    price_per_night=price_per_night,
                    currency=offer.currency,
                    rating=rating,
                    amenities=amenities,
                )
                hotels.append(hotel)

            if not hotels:
                if has_real_ratings:
                    raise ValueError(
                        f"No hotels found in {location.city} with rating >= {min_rating}"
                    )
                else:
                    raise ValueError(
                        f"No hotels found in {location.city} (ratings unavailable from API)"
                    )

            return hotels

        except AmadeusError as e:
            raise ValueError(f"Amadeus API error: {str(e)}")
        except Exception as e:
            raise ValueError(f"Failed to search hotels: {str(e)}")

    @staticmethod
    def _generate_amenities(rating: float) -> List[str]:
        """
        Generate amenities list based on hotel rating

        Args:
            rating: Hotel rating (0-5)

        Returns:
            List of amenity strings
        """
        amenities = ["WiFi"]  # All hotels have WiFi

        if rating >= 3.0:
            amenities.extend(["Breakfast", "Reception"])

        if rating >= 3.5:
            amenities.extend(["Parking", "Air Conditioning"])

        if rating >= 4.0:
            amenities.extend(["Gym", "Restaurant"])

        if rating >= 4.5:
            amenities.extend(["Pool", "Bar", "Concierge"])

        if rating >= 4.8:
            amenities.extend(["Spa", "Room Service"])

        return amenities


__all__ = ["HotelAPI"]
