from langchain.tools import BaseTool
from typing import Optional, Type
from pydantic import BaseModel, Field
from datetime import date
from src.core.apis.flights import FlightAPI
from src.core.apis.hotels import HotelAPI
from src.core.apis.weather import WeatherAPI
from src.core.apis.exchange_rate import ExchangeRateAPI
from src.core.models.schemas import Location


class FlightSearchInput(BaseModel):
    origin_city: str = Field(..., description="Origin city name")
    origin_country: str = Field(..., description="Origin country name")
    destination_city: str = Field(..., description="Destination city name")
    destination_country: str = Field(..., description="Destination country name")
    departure_date: str = Field(..., description="Departure date in ISO format (YYYY-MM-DD)")
    return_date: Optional[str] = Field(None, description="Return date in ISO format (optional)")
    passengers: int = Field(1, description="Number of passengers")
    class_type: str = Field("economy", description="Flight class: economy, business, or first")


class FlightSearchTool(BaseTool):
    name: str = "search_flights"
    description: str = "Search for available flights between two locations on specific dates"
    args_schema: Type[BaseModel] = FlightSearchInput

    def _run(
        self,
        origin_city: str,
        origin_country: str,
        destination_city: str,
        destination_country: str,
        departure_date: str,
        return_date: Optional[str] = None,
        passengers: int = 1,
        class_type: str = "economy"
    ) -> str:
        api = FlightAPI()
        origin = Location(city=origin_city, country=origin_country)
        destination = Location(city=destination_city, country=destination_country)

        flights = api.search_flights(
            origin=origin,
            destination=destination,
            departure_date=departure_date,
            return_date=return_date,
            passengers=passengers,
            class_type=class_type
        )

        result = f"Found {len(flights)} flights:\n"
        for flight in flights:
            result += f"- {flight.airline} {flight.flight_number}: ${flight.price} ({flight.class_type})\n"
            result += f"  Departure: {flight.departure_time.strftime('%Y-%m-%d %H:%M')}\n"
            result += f"  Arrival: {flight.arrival_time.strftime('%Y-%m-%d %H:%M')}\n"

        return result


class HotelSearchInput(BaseModel):
    city: str = Field(..., description="City name")
    country: str = Field(..., description="Country name")
    check_in: str = Field(..., description="Check-in date in ISO format (YYYY-MM-DD)")
    check_out: str = Field(..., description="Check-out date in ISO format (YYYY-MM-DD)")
    guests: int = Field(1, description="Number of guests")
    min_rating: float = Field(0.0, description="Minimum hotel rating (0-5)")


class HotelSearchTool(BaseTool):
    name: str = "search_hotels"
    description: str = "Search for available hotels in a location for specific dates"
    args_schema: Type[BaseModel] = HotelSearchInput

    def _run(
        self,
        city: str,
        country: str,
        check_in: str,
        check_out: str,
        guests: int = 1,
        min_rating: float = 0.0
    ) -> str:
        api = HotelAPI()
        location = Location(city=city, country=country)

        hotels = api.search_hotels(
            location=location,
            check_in=date.fromisoformat(check_in),
            check_out=date.fromisoformat(check_out),
            guests=guests,
            min_rating=min_rating
        )

        result = f"Found {len(hotels)} hotels:\n"
        for hotel in hotels:
            result += f"- {hotel.name}: ${hotel.price_per_night}/night (Rating: {hotel.rating})\n"
            result += f"  Amenities: {', '.join(hotel.amenities)}\n"

        return result


class WeatherForecastInput(BaseModel):
    city: str = Field(..., description="City name")
    country: str = Field(..., description="Country name")
    start_date: str = Field(..., description="Start date in ISO format (YYYY-MM-DD)")
    days: int = Field(7, description="Number of days to forecast")


class WeatherForecastTool(BaseTool):
    name: str = "get_weather_forecast"
    description: str = "Get weather forecast for a location for a specified number of days"
    args_schema: Type[BaseModel] = WeatherForecastInput

    def _run(
        self,
        city: str,
        country: str,
        start_date: str,
        days: int = 7
    ) -> str:
        api = WeatherAPI()
        location = Location(city=city, country=country)

        forecasts = api.get_forecast(
            location=location,
            start_date=date.fromisoformat(start_date),
            days=days
        )

        result = f"Weather forecast for {city}, {country}:\n"
        for forecast in forecasts:
            result += f"- {forecast.date}: {forecast.condition}, {forecast.temperature_celsius:.1f}°C\n"
            result += f"  Humidity: {forecast.humidity}%, Precipitation: {forecast.precipitation_probability}%\n"

        return result


class ExchangeRateInput(BaseModel):
    from_currency: str = Field(..., description="Source currency code (e.g., USD)")
    to_currency: str = Field(..., description="Target currency code (e.g., EUR)")
    amount: Optional[float] = Field(None, description="Amount to convert (optional)")


class ExchangeRateTool(BaseTool):
    name: str = "get_exchange_rate"
    description: str = "Get exchange rate between two currencies and optionally convert an amount"
    args_schema: Type[BaseModel] = ExchangeRateInput

    def _run(
        self,
        from_currency: str,
        to_currency: str,
        amount: Optional[float] = None
    ) -> str:
        api = ExchangeRateAPI()
        rate_info = api.get_rate(from_currency, to_currency)

        result = f"Exchange rate: 1 {from_currency} = {rate_info.rate:.4f} {to_currency}\n"

        if amount:
            converted = api.convert(amount, from_currency, to_currency)
            result += f"{amount} {from_currency} = {converted:.2f} {to_currency}"

        return result


def get_all_tools():
    return [
        FlightSearchTool(),
        HotelSearchTool(),
        WeatherForecastTool(),
        ExchangeRateTool()
    ]
