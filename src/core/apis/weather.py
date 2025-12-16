"""
WeatherAPI - Unified weather service using OpenMeteo
"""

from datetime import date, timedelta
from typing import Tuple

import httpx

from src.core.apis._core import (
    run_async,
    OpenMeteoError,
    get_weather as core_get_weather,
    OpenMeteoSettings,
)
from src.core.models.schemas import Weather, Location


# WMO Weather Code Mapping
# Based on: https://open-meteo.com/en/docs
WMO_CODE_MAP = {
    0: "Sunny",
    1: "Partly Cloudy",
    2: "Partly Cloudy",
    3: "Cloudy",
    45: "Foggy",
    48: "Foggy",
    51: "Drizzle",
    53: "Drizzle",
    55: "Drizzle",
    56: "Drizzle",
    57: "Drizzle",
    61: "Rainy",
    63: "Rainy",
    65: "Rainy",
    66: "Rainy",
    67: "Rainy",
    80: "Rainy",
    81: "Rainy",
    82: "Rainy",
    71: "Snowy",
    73: "Snowy",
    75: "Snowy",
    77: "Snowy",
    85: "Snowy",
    86: "Snowy",
    95: "Stormy",
    96: "Stormy",
    99: "Stormy",
}


async def geocode_location(location: Location, timeout: float = 10.0) -> Tuple[float, float]:
    """
    Convert Location object to lat/long coordinates using OpenMeteo geocoding

    Args:
        location: Location object with city and country
        timeout: Request timeout in seconds

    Returns:
        Tuple of (latitude, longitude)

    Raises:
        ValueError: If geocoding fails or location not found
    """
    # If location already has coordinates, return them
    if location.latitude is not None and location.longitude is not None:
        return location.latitude, location.longitude

    # Use OpenMeteo geocoding API
    url = "https://geocoding-api.open-meteo.com/v1/search"
    params = {
        "name": location.city,
        "count": 1,
        "language": "en",
        "format": "json",
    }

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

            if not data.get("results"):
                raise ValueError(f"Could not geocode location: {location.city}, {location.country}")

            result = data["results"][0]
            return result["latitude"], result["longitude"]

    except httpx.HTTPStatusError as e:
        raise ValueError(f"Geocoding API error: {e.response.status_code}")
    except httpx.RequestError as e:
        raise ValueError(f"Geocoding request failed: {str(e)}")
    except (KeyError, IndexError) as e:
        raise ValueError(f"Invalid geocoding response format: {str(e)}")


class WeatherAPI:
    """
    Unified Weather API service using OpenMeteo
    """

    def __init__(self):
        """Initialize the weather API with default settings"""
        self.settings = OpenMeteoSettings()

    def get_forecast(
        self, location: Location, start_date: date, days: int = 7
    ) -> list[Weather]:
        """
        Get weather forecast for a location

        Args:
            location: Location object with city and country
            start_date: Start date for forecast
            days: Number of days to forecast (default: 7)

        Returns:
            List of Weather objects

        Raises:
            ValueError: If API call fails (returned as text to agent)
        """
        try:
            # Geocode location to get coordinates
            latitude, longitude = run_async(geocode_location(location))

            # Get weather data from OpenMeteo
            weather_response = run_async(
                core_get_weather(
                    self.settings,
                    latitude=latitude,
                    longitude=longitude,
                    timezone="auto",
                    forecast_days=days,
                )
            )

            # Convert core API response to Weather models
            weather_list = []

            for i, daily_forecast in enumerate(weather_response.daily):
                forecast_date = start_date + timedelta(days=i)

                # Map WMO weather codes to conditions
                weather_code = daily_forecast.weather_code
                condition = WMO_CODE_MAP.get(weather_code, "Cloudy")

                # Use average temp from min/max
                avg_temp = (daily_forecast.temp_max + daily_forecast.temp_min) / 2

                # Estimate humidity from precipitation
                # Simple heuristic: more precipitation = higher humidity
                humidity = min(100, int(50 + daily_forecast.precipitation * 2))

                # Estimate precipitation probability from precipitation amount
                # Simple heuristic: >0mm means >0% probability
                precip_prob = min(100, int(daily_forecast.precipitation * 10))

                weather = Weather(
                    location=location,
                    date=forecast_date,
                    temperature_celsius=avg_temp,
                    condition=condition,
                    humidity=humidity,
                    precipitation_probability=precip_prob,
                )
                weather_list.append(weather)

            return weather_list

        except OpenMeteoError as e:
            raise ValueError(f"Weather API error: {str(e)}")
        except Exception as e:
            raise ValueError(f"Failed to get weather forecast: {str(e)}")


__all__ = ["WeatherAPI"]
