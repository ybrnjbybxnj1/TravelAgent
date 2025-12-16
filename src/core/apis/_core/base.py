"""
Core utilities for API operations
"""

import asyncio
from typing import Optional, Any


class APIError(Exception):
    """Base exception for API errors"""

    def __init__(self, message: str, status_code: Optional[int] = None):
        """
        Initialize APIError

        Args:
            message: Error message
            status_code: Optional HTTP status code
        """
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)

    def __str__(self) -> str:
        if self.status_code:
            return f"APIError({self.status_code}): {self.message}"
        return f"APIError: {self.message}"


# Event loop management
_event_loop: Optional[asyncio.AbstractEventLoop] = None


def get_event_loop() -> asyncio.AbstractEventLoop:
    """
    Get or create the event loop for async operations

    Returns:
        Running event loop
    """
    global _event_loop
    if _event_loop is None or _event_loop.is_closed():
        try:
            _event_loop = asyncio.get_event_loop()
            if _event_loop.is_closed():
                _event_loop = asyncio.new_event_loop()
                asyncio.set_event_loop(_event_loop)
        except RuntimeError:
            _event_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(_event_loop)
    return _event_loop


def run_async(coro: Any) -> Any:
    """
    Run an async coroutine in the managed event loop

    Args:
        coro: Coroutine to run

    Returns:
        Result of the coroutine
    """
    loop = get_event_loop()
    if loop.is_running():
        return asyncio.ensure_future(coro, loop=loop)
    else:
        return loop.run_until_complete(coro)
