"""
ExchangeRateAPI - Unified class for exchange rate operations
"""

import os
from datetime import datetime

from src.core.apis._core import (
    run_async,
    ExchangeRateError,
    ExchangeRateSettings,
    convert as core_convert,
    get_rates as core_get_rates,
)
from src.core.models.schemas import ExchangeRate


def _create_exchangerate_settings() -> ExchangeRateSettings:
    """Create ExchangeRateSettings from environment variables"""
    return ExchangeRateSettings(
        base_url=os.getenv("EXCHANGERATE_BASE_URL", "https://api.exchangerate-api.com/v4/latest"),
        timeout=float(os.getenv("EXCHANGERATE_TIMEOUT", "10.0")),
    )


class ExchangeRateAPI:
    """
    Unified Exchange rate API
    """

    def __init__(self):
        """Initialize the exchange rate API with settings"""
        self.settings = _create_exchangerate_settings()

    def get_rate(self, from_currency: str, to_currency: str) -> ExchangeRate:
        """
        Get exchange rate between two currencies

        Args:
            from_currency: Source currency code (e.g., "USD")
            to_currency: Target currency code (e.g., "EUR")

        Returns:
            ExchangeRate object with rate and timestamp

        Raises:
            ValueError: If API call fails
        """
        try:
            rates_response = run_async(core_get_rates(self.settings, from_currency))

            rate = rates_response.rates.get(to_currency)
            if rate is None:
                raise ValueError(
                    f"Exchange rate not available for {from_currency} to {to_currency}. "
                    f"Available currencies: {', '.join(list(rates_response.rates.keys())[:10])}"
                )

            return ExchangeRate(
                from_currency=from_currency,
                to_currency=to_currency,
                rate=rate,
                timestamp=datetime.now(),
            )

        except ExchangeRateError as e:
            raise ValueError(f"Exchange rate API error: {str(e)}")
        except Exception as e:
            raise ValueError(f"Failed to get exchange rate: {str(e)}")

    def convert(self, amount: float, from_currency: str, to_currency: str) -> float:
        """
        Convert amount from one currency to another

        Args:
            amount: Amount to convert
            from_currency: Source currency code
            to_currency: Target currency code

        Returns:
            Converted amount

        Raises:
            ValueError: If API call fails
        """
        try:
            converted = run_async(
                core_convert(self.settings, amount, from_currency, to_currency)
            )
            return converted

        except ExchangeRateError as e:
            raise ValueError(f"Exchange rate API error: {str(e)}")
        except Exception as e:
            raise ValueError(f"Failed to convert currency: {str(e)}")


__all__ = ["ExchangeRateAPI"]
