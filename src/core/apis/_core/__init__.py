"""
Core API implementations - low-level HTTP clients and SDK wrappers
"""

from .base import APIError, run_async, get_event_loop
from .amadeus import (
    AmadeusSettings,
    AmadeusError,
    FlightOffer,
    FlightSegment,
    HotelOffer,
    search_flights,
    search_hotels,
)
from .exchangerate import (
    ExchangeRateSettings,
    ExchangeRateError,
    ExchangeRates,
    get_rates,
    convert,
)
from .openmeteo import (
    OpenMeteoSettings,
    OpenMeteoError,
    WeatherResponse,
    CurrentWeather,
    DailyForecast,
    get_weather,
)

__all__ = [
    "APIError",
    "run_async",
    "get_event_loop",
    "AmadeusSettings",
    "AmadeusError",
    "FlightOffer",
    "FlightSegment",
    "HotelOffer",
    "search_flights",
    "search_hotels",
    "ExchangeRateSettings",
    "ExchangeRateError",
    "ExchangeRates",
    "get_rates",
    "convert",
    "OpenMeteoSettings",
    "OpenMeteoError",
    "WeatherResponse",
    "CurrentWeather",
    "DailyForecast",
    "get_weather",
]
