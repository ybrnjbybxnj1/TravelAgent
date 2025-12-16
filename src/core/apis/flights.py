"""
FlightAPI - Unified flight search API using Amadeus
"""

import os
from datetime import datetime
from typing import List, Optional

from airports import Airports

from src.core.apis._core import (
    AmadeusError,
    AmadeusSettings,
    run_async,
    search_flights as core_search_flights,
)
from src.core.models.schemas import Flight, Location

# Initialize airports library
_airports = Airports()


# Map of major cities to their main airport IATA codes
_CITY_TO_MAIN_AIRPORT = {
    # Europe
    "paris": "CDG",
    "london": "LHR",
    "berlin": "BER",
    "amsterdam": "AMS",
    "frankfurt": "FRA",
    "madrid": "MAD",
    "barcelona": "BCN",
    "rome": "FCO",
    "milan": "MXP",
    "vienna": "VIE",
    "zurich": "ZRH",
    "munich": "MUC",
    "brussels": "BRU",
    "lisbon": "LIS",
    "dublin": "DUB",
    "prague": "PRG",
    "warsaw": "WAW",
    "athens": "ATH",
    "stockholm": "ARN",
    "copenhagen": "CPH",
    "oslo": "OSL",
    "helsinki": "HEL",
    # North America
    "new york": "JFK",
    "los angeles": "LAX",
    "chicago": "ORD",
    "san francisco": "SFO",
    "miami": "MIA",
    "toronto": "YYZ",
    "vancouver": "YVR",
    "montreal": "YUL",
    "washington": "IAD",
    "boston": "BOS",
    "seattle": "SEA",
    "atlanta": "ATL",
    "dallas": "DFW",
    "denver": "DEN",
    "las vegas": "LAS",
    # Asia
    "tokyo": "NRT",
    "beijing": "PEK",
    "shanghai": "PVG",
    "hong kong": "HKG",
    "singapore": "SIN",
    "seoul": "ICN",
    "bangkok": "BKK",
    "dubai": "DXB",
    "mumbai": "BOM",
    "delhi": "DEL",
    "kuala lumpur": "KUL",
    "jakarta": "CGK",
    "taipei": "TPE",
    "osaka": "KIX",
    "istanbul": "IST",
    "doha": "DOH",
    "abu dhabi": "AUH",
    # Russia/CIS
    "moscow": "SVO",
    "saint petersburg": "LED",
    # Australia/Oceania
    "sydney": "SYD",
    "melbourne": "MEL",
    "auckland": "AKL",
    # South America
    "sao paulo": "GRU",
    "rio de janeiro": "GIG",
    "buenos aires": "EZE",
    "lima": "LIM",
    "bogota": "BOG",
    # Africa
    "johannesburg": "JNB",
    "cairo": "CAI",
    "nairobi": "NBO",
    "lagos": "LOS",
    "cape town": "CPT",
}


def get_iata_code_for_city(city: str, country: Optional[str] = None) -> str:
    """
    Get IATA airport code for a city using airports library

    Args:
        city: City name
        country: Optional country name for disambiguation

    Returns:
        3-letter IATA code for the main airport in the city

    Raises:
        ValueError: If no airport found for the city
    """
    # Check main airport mapping first (handles major cities)
    city_lower = city.lower().strip()
    if city_lower in _CITY_TO_MAIN_AIRPORT:
        return _CITY_TO_MAIN_AIRPORT[city_lower]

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

    # Get the first airport's IATA code
    airport = airports[0]
    iata_code = airport.get("iata")

    if not iata_code:
        raise ValueError(f"No IATA code found for airport in {city}")

    return iata_code


def parse_iso_datetime(iso_string: str) -> datetime:
    """
    Parse ISO datetime string to datetime object

    Args:
        iso_string: ISO format datetime string

    Returns:
        datetime object
    """
    # Handle various ISO formats
    for fmt in [
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
    ]:
        try:
            return datetime.strptime(iso_string.split('+')[0].split('Z')[0], fmt)
        except ValueError:
            continue

    # Fallback: try fromisoformat
    try:
        return datetime.fromisoformat(iso_string.replace('Z', '+00:00'))
    except ValueError:
        raise ValueError(f"Could not parse datetime: {iso_string}")


def _create_amadeus_settings() -> AmadeusSettings:
    """Create AmadeusSettings from environment variables"""
    return AmadeusSettings(
        api_key=os.getenv("AMADEUS_API_KEY", ""),
        api_secret=os.getenv("AMADEUS_API_SECRET", ""),
        base_url=os.getenv("AMADEUS_BASE_URL", "https://test.api.amadeus.com"),
        timeout=float(os.getenv("AMADEUS_TIMEOUT", "60.0")),
    )


class FlightAPI:
    """
    Flight API adapter that wraps core.apis.amadeus
    """

    def __init__(self):
        """Initialize the flight API"""
        settings = _create_amadeus_settings()
        if not settings.api_key or not settings.api_secret:
            raise ValueError(
                "Amadeus API credentials not configured. "
                "Set AMADEUS_API_KEY and AMADEUS_API_SECRET environment variables."
            )

        self.settings = settings

    def search_flights(
        self,
        origin: Location,
        destination: Location,
        departure_date: str,
        return_date: Optional[str] = None,
        passengers: int = 1,
        class_type: str = "economy",
    ) -> List[Flight]:
        """
        Search for flights between two locations

        Args:
            origin: Origin location
            destination: Destination location
            departure_date: Departure date (ISO format string or date object)
            return_date: Optional return date for round-trip
            passengers: Number of passengers (default: 1)
            class_type: Flight class ("economy", "business", "first")

        Returns:
            List of Flight objects

        Raises:
            ValueError: If API call fails (returned as text to agent)
        """
        try:
            # Validate dates
            dep_date = datetime.strptime(departure_date, "%Y-%m-%d").date()
            today = datetime.now().date()

            if dep_date < today:
                raise ValueError(f"Departure date {departure_date} is in the past")

            if return_date:
                ret_date = datetime.strptime(return_date, "%Y-%m-%d").date()
                if ret_date < dep_date:
                    raise ValueError(f"Return date {return_date} must be after departure date {departure_date}")

            # Get IATA codes for origin and destination
            origin_code = get_iata_code_for_city(origin.city, origin.country)
            dest_code = get_iata_code_for_city(destination.city, destination.country)

            # Map class type to Amadeus format
            travel_class = class_type.upper()
            if travel_class not in ["ECONOMY", "PREMIUM_ECONOMY", "BUSINESS", "FIRST"]:
                travel_class = "ECONOMY"

            # Search flights using Amadeus API
            flight_offers = run_async(
                core_search_flights(
                    self.settings,
                    origin=origin_code,
                    destination=dest_code,
                    departure_date=departure_date,
                    return_date=return_date,
                    adults=passengers,
                    travel_class=travel_class,
                    currency="USD",
                    max_results=10,
                )
            )

            if not flight_offers:
                raise ValueError(
                    f"No flights found from {origin.city} to {destination.city} "
                    f"on {departure_date}"
                )

            # Convert core FlightOffer models to src Flight models
            flights = []
            for offer in flight_offers:
                # For each flight offer, we create Flight objects for each segment
                # In Amadeus, one offer can have multiple segments (with stops)
                # We'll create one Flight object representing the entire journey

                if not offer.segments:
                    continue

                first_segment = offer.segments[0]
                last_segment = offer.segments[-1]

                # Parse departure and arrival times
                dep_time = parse_iso_datetime(first_segment.departure["at"])
                arr_time = parse_iso_datetime(last_segment.arrival["at"])

                # Extract airport codes for locations
                dep_airport = first_segment.departure.get("iataCode", origin_code)
                arr_airport = last_segment.arrival.get("iataCode", dest_code)

                # Create Flight object
                flight = Flight(
                    flight_number=f"{first_segment.carrier}{first_segment.flight_number}",
                    airline=first_segment.carrier,  # Could be enhanced with airline name lookup
                    departure=Location(
                        city=origin.city,
                        country=origin.country,
                        latitude=origin.latitude,
                        longitude=origin.longitude,
                    ),
                    arrival=Location(
                        city=destination.city,
                        country=destination.country,
                        latitude=destination.latitude,
                        longitude=destination.longitude,
                    ),
                    departure_time=dep_time,
                    arrival_time=arr_time,
                    price=float(offer.price),
                    currency=offer.currency,
                    class_type=class_type,
                )
                flights.append(flight)

            return flights

        except AmadeusError as e:
            raise ValueError(f"Amadeus API error: {str(e)}")
        except Exception as e:
            raise ValueError(f"Failed to search flights: {str(e)}")


__all__ = ["FlightAPI"]
