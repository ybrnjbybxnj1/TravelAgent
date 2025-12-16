"""
Travel APIs using real-world data sources from core.apis
"""

from .exchange_rate import ExchangeRateAPI
from .flights import FlightAPI
from .hotels import HotelAPI
from .weather import WeatherAPI

__all__ = [
    "ExchangeRateAPI",
    "FlightAPI",
    "HotelAPI",
    "WeatherAPI",
]
