import httpx
from pydantic import BaseModel

from .base import APIError


class ExchangeRateSettings(BaseModel):
    base_url: str = "https://api.exchangerate-api.com/v4/latest"
    timeout: float = 10.0


class ExchangeRates(BaseModel):
    base: str
    rates: dict[str, float]


class ExchangeRateError(APIError):
    def __init__(self, message: str, status_code: int | None = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message, status_code)


async def get_rates(
    settings: ExchangeRateSettings, base_currency: str = "USD"
) -> ExchangeRates:
    async with httpx.AsyncClient(timeout=settings.timeout) as client:
        try:
            response = await client.get(f"{settings.base_url}/{base_currency}")
            response.raise_for_status()
            data = response.json()
            return ExchangeRates(base=data.get("base"), rates=data.get("rates", {}))
        except httpx.HTTPStatusError as e:
            raise ExchangeRateError(
                f"HTTP {e.response.status_code}: {e.response.text}",
                status_code=e.response.status_code,
            )
        except httpx.RequestError as e:
            raise ExchangeRateError(f"Request failed: {str(e)}")
        except (KeyError, ValueError) as e:
            raise ExchangeRateError(f"Invalid response format: {str(e)}")


async def convert(
    settings: ExchangeRateSettings,
    amount: float,
    from_currency: str,
    to_currency: str,
) -> float:
    rates = await get_rates(settings, from_currency)
    if to_currency not in rates.rates:
        raise ExchangeRateError(
            f"Currency {to_currency} not found in exchange rates for {from_currency}"
        )
    return amount * rates.rates[to_currency]
