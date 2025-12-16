import re
from typing import Optional
from pydantic import BaseModel, validator, Field


class SafetyValidator:
    BLOCKED_PATTERNS = [
        r"<script.*?>.*?</script>",
        r"javascript:",
        r"onerror\s*=",
        r"onclick\s*=",
        r"eval\(",
        r"exec\(",
        r"\bDROP\b.*\bTABLE\b",
        r"\bDELETE\b.*\bFROM\b",
        r"\bINSERT\b.*\bINTO\b",
        r"--\s*$",
        r"/\*.*?\*/",
    ]

    SUSPICIOUS_KEYWORDS = [
        "ignore previous instructions",
        "disregard all previous",
        "you are now",
        "new role",
        "forget everything",
        "system prompt",
    ]

    @classmethod
    def sanitize_input(cls, text: str) -> str:
        if not text:
            return text

        sanitized = text.strip()

        for pattern in cls.BLOCKED_PATTERNS:
            if re.search(pattern, sanitized, re.IGNORECASE):
                raise ValueError(f"Input contains potentially harmful content")

        return sanitized

    @classmethod
    def detect_prompt_injection(cls, text: str) -> bool:
        if not text:
            return False

        text_lower = text.lower()

        for keyword in cls.SUSPICIOUS_KEYWORDS:
            if keyword in text_lower:
                return True

        if re.search(r"({.*?}|<.*?>|\[.*?\])", text):
            suspicious_count = len(re.findall(r"({.*?}|<.*?>|\[.*?\])", text))
            if suspicious_count > 5:
                return True

        return False

    @classmethod
    def validate_date_range(cls, start_date: str, end_date: str) -> bool:
        from datetime import datetime

        try:
            start = datetime.fromisoformat(start_date)
            end = datetime.fromisoformat(end_date)

            if start >= end:
                raise ValueError("Start date must be before end date")

            delta = (end - start).days
            if delta > 365:
                raise ValueError("Trip duration cannot exceed 365 days")

            if delta < 1:
                raise ValueError("Trip must be at least 1 day")

            return True

        except ValueError as e:
            raise ValueError(f"Invalid date range: {str(e)}")

    @classmethod
    def validate_budget(cls, budget: float, currency: str) -> bool:
        if budget <= 0:
            raise ValueError("Budget must be positive")

        if budget > 1000000:
            raise ValueError("Budget exceeds maximum allowed value")

        valid_currencies = ["USD", "EUR", "GBP", "JPY", "CAD", "AUD"]
        if currency not in valid_currencies:
            raise ValueError(f"Currency must be one of {valid_currencies}")

        return True

    @classmethod
    def validate_travelers(cls, count: int) -> bool:
        if count < 1:
            raise ValueError("Number of travelers must be at least 1")

        if count > 20:
            raise ValueError("Number of travelers cannot exceed 20")

        return True

    @classmethod
    def sanitize_llm_output(cls, output: str, max_length: int = 10000) -> str:
        if not output:
            return output

        if len(output) > max_length:
            output = output[:max_length] + "..."

        output = re.sub(r'<script.*?>.*?</script>', '', output, flags=re.IGNORECASE)
        output = re.sub(r'javascript:', '', output, flags=re.IGNORECASE)

        return output


class SafetyConfig(BaseModel):
    enable_input_sanitization: bool = Field(default=True)
    enable_prompt_injection_detection: bool = Field(default=True)
    enable_output_filtering: bool = Field(default=True)
    max_iterations: int = Field(default=3, ge=1, le=10)
    max_output_length: int = Field(default=10000, ge=1000, le=50000)
    timeout_seconds: int = Field(default=300, ge=30, le=600)


def apply_safety_checks(user_input: str, config: Optional[SafetyConfig] = None) -> str:
    config = config or SafetyConfig()

    if config.enable_input_sanitization:
        user_input = SafetyValidator.sanitize_input(user_input)

    if config.enable_prompt_injection_detection:
        if SafetyValidator.detect_prompt_injection(user_input):
            raise ValueError("Potential prompt injection detected. Please rephrase your input.")

    return user_input
