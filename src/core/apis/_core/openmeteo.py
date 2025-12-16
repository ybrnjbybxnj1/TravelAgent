from pydantic import BaseModel
import httpx

from .base import APIError


class OpenMeteoSettings(BaseModel):
    base_url: str = "https://api.open-meteo.com/v1"
    timeout: float = 30.0


class CurrentWeather(BaseModel):
    temperature: float
    humidity: float
    apparent_temperature: float
    weather_code: int
    wind_speed: float
    precipitation: float


class DailyForecast(BaseModel):
    date: str
    temp_max: float
    temp_min: float
    weather_code: int
    precipitation: float
    wind_speed_max: float
    uv_index_max: float


class WeatherResponse(BaseModel):
    current: CurrentWeather
    daily: list[DailyForecast]
    timezone: str


class OpenMeteoError(APIError):
    def __init__(self, message: str, status_code: int | None = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


async def get_weather(
    settings: OpenMeteoSettings,
    latitude: float,
    longitude: float,
    timezone: str = "auto",
    forecast_days: int = 7
) -> WeatherResponse:
    async with httpx.AsyncClient(timeout=settings.timeout) as client:
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "timezone": timezone,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation",
            "daily": "temperature_2m_max,temperature_2m_min,weather_code,precipitation_sum,wind_speed_10m_max,uv_index_max",
            "forecast_days": forecast_days,
        }

        try:
            response = await client.get(f"{settings.base_url}/forecast", params=params)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as e:
            raise OpenMeteoError(
                f"HTTP {e.response.status_code}: {e.response.text}",
                status_code=e.response.status_code,
            )
        except httpx.RequestError as e:
            raise OpenMeteoError(f"Request failed: {str(e)}")
        except (KeyError, ValueError) as e:
            raise OpenMeteoError(f"Invalid response format: {str(e)}")

        current_data = data.get("current", {})
        daily_data = data.get("daily", {})

        current_weather = CurrentWeather(
            temperature=current_data.get("temperature_2m", 0.0),
            humidity=current_data.get("relative_humidity_2m", 0.0),
            apparent_temperature=current_data.get("apparent_temperature", 0.0),
            weather_code=current_data.get("weather_code", 0),
            wind_speed=current_data.get("wind_speed_10m", 0.0),
            precipitation=current_data.get("precipitation", 0.0),
        )

        daily_forecasts = []
        dates = daily_data.get("time", [])
        temps_max = daily_data.get("temperature_2m_max", [])
        temps_min = daily_data.get("temperature_2m_min", [])
        weather_codes = daily_data.get("weather_code", [])
        precip_sums = daily_data.get("precipitation_sum", [])
        wind_speeds_max = daily_data.get("wind_speed_10m_max", [])
        uv_indices_max = daily_data.get("uv_index_max", [])

        for i in range(len(dates)):
            daily_forecasts.append(
                DailyForecast(
                    date=dates[i] if i < len(dates) else "",
                    temp_max=temps_max[i] if i < len(temps_max) else 0.0,
                    temp_min=temps_min[i] if i < len(temps_min) else 0.0,
                    weather_code=weather_codes[i] if i < len(weather_codes) else 0,
                    precipitation=precip_sums[i] if i < len(precip_sums) else 0.0,
                    wind_speed_max=wind_speeds_max[i] if i < len(wind_speeds_max) else 0.0,
                    uv_index_max=uv_indices_max[i] if i < len(uv_indices_max) else 0.0,
                )
            )

        return WeatherResponse(
            current=current_weather,
            daily=daily_forecasts,
            timezone=data.get("timezone", "UTC"),
        )
