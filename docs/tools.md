# Tools deep dive

## Tool architecture

All tools inherit from LangChain's `BaseTool` with Pydantic schema validation.

**Base pattern**

```python
from langchain.tools import BaseTool
from pydantic import BaseModel, Field
from typing import Optional, Type

class MyToolInput(BaseModel):
    param1: str = Field(..., description="Parameter description")
    param2: int = Field(default=10, description="Optional parameter")

class MyTool(BaseTool):
    name: str = "my_tool"
    description: str = "What this tool does"
    args_schema: Type[BaseModel] = MyToolInput

    def _run(self, param1: str, param2: int = 10) -> str:
        # Tool implementation
        return result
```

**Benefits**
- **Type Safety**: Pydantic validates inputs at runtime
- **Auto Documentation**: Schemas generate tool descriptions for LLM
- **Error handling** Invalid inputs rejected before execution

## API tools

### 1. Flight search tool

**File** is `src/core/tools/travel_tools.py`

**Schema**

```python
class FlightSearchInput(BaseModel):
    origin_city: str = Field(..., description="Origin city name")
    origin_country: str = Field(..., description="Origin country name")
    destination_city: str = Field(..., description="Destination city name")
    destination_country: str = Field(..., description="Destination country name")
    departure_date: str = Field(..., description="Departure date in ISO format (YYYY-MM-DD)")
    return_date: Optional[str] = Field(None, description="Return date in ISO format (optional)")
    passengers: int = Field(1, description="Number of passengers")
    class_type: str = Field("economy", description="Flight class: economy, business, or first")
```

**Implementation**

```python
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
```

**Backend API** is `src/core/apis/flights.py`

```python
class FlightAPI:
    def __init__(self):
        self.amadeus_api = AmadeusAPI()

    def search_flights(
        self,
        origin: Location,
        destination: Location,
        departure_date: str,
        return_date: Optional[str] = None,
        passengers: int = 1,
        class_type: str = "economy"
    ) -> List[Flight]:
        try:
            # Get IATA codes for cities
            origin_code = self._get_airport_code(origin)
            dest_code = self._get_airport_code(destination)

            # Call Amadeus API
            response = self.amadeus_api.search_flights(
                origin=origin_code,
                destination=dest_code,
                departure_date=departure_date,
                return_date=return_date,
                passengers=passengers,
                travel_class=class_type.upper()
            )

            # Parse response
            flights = self._parse_flight_offers(response)
            return flights

        except AmadeusAPIError as e:
            # Fallback to mock data
            return self._mock_flights(origin, destination, departure_date)
```

**Amadeus integration** is `src/core/apis/_core/amadeus.py`

```python
from amadeus import Client, ResponseError

class AmadeusAPI:
    def __init__(self):
        self.client = Client(
            client_id=os.getenv('AMADEUS_API_KEY'),
            client_secret=os.getenv('AMADEUS_API_SECRET')
        )

    def search_flights(self, origin: str, destination: str, departure_date: str, **kwargs):
        try:
            response = self.client.shopping.flight_offers_search.get(
                originLocationCode=origin,
                destinationLocationCode=destination,
                departureDate=departure_date,
                adults=kwargs.get('passengers', 1),
                travelClass=kwargs.get('travel_class', 'ECONOMY'),
                returnDate=kwargs.get('return_date'),
                max=10
            )
            return response.data
        except ResponseError as e:
            raise AmadeusAPIError(f"Flight search failed: {e.description}")
```

**Error handling**

1. **Invalid IATA Code**: Fallback to coordinate-based search
2. **API Rate Limit**: Return mock data with warning
3. **Network Timeout**: Retry once, then mock data
4. **Invalid Dates**: Raise clear error message

**Output format**

```
Found 8 flights:
- BA 303: $240 (economy)
  Departure: 2025-03-15 08:30
  Arrival: 2025-03-15 11:00
- AF 1280: $265 (economy)
  Departure: 2025-03-15 09:15
  Arrival: 2025-03-15 11:45
...
```

### 2. Hotel search tool

**Schema**

```python
class HotelSearchInput(BaseModel):
    city: str = Field(..., description="City name")
    country: str = Field(..., description="Country name")
    check_in: str = Field(..., description="Check-in date in ISO format (YYYY-MM-DD)")
    check_out: str = Field(..., description="Check-out date in ISO format (YYYY-MM-DD)")
    guests: int = Field(1, description="Number of guests")
    min_rating: float = Field(0.0, description="Minimum hotel rating (0-5)")
```

**Implementation**

```python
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
```

**Backend API** is `src/core/apis/hotels.py`

```python
class HotelAPI:
    def __init__(self):
        self.amadeus_api = AmadeusAPI()

    def search_hotels(
        self,
        location: Location,
        check_in: date,
        check_out: date,
        guests: int = 1,
        min_rating: float = 0.0
    ) -> List[Hotel]:
        try:
            # Get city geocode
            lat, lon = self._geocode_city(location)

            # Search hotels by location
            response = self.amadeus_api.search_hotels(
                latitude=lat,
                longitude=lon,
                check_in=check_in.isoformat(),
                check_out=check_out.isoformat(),
                guests=guests,
                min_rating=min_rating
            )

            hotels = self._parse_hotel_offers(response)
            return hotels

        except AmadeusAPIError as e:
            return self._mock_hotels(location, check_in, check_out)
```

**Output format**

```
Found 12 hotels:
- Hotel Elysées Regencia: $180/night (Rating: 4.2)
  Amenities: WiFi, Breakfast, Concierge
- Le Marais Boutique: $150/night (Rating: 4.0)
  Amenities: WiFi, Air conditioning
...
```

### 3. Weather forecast tool

**Schema**

```python
class WeatherForecastInput(BaseModel):
    city: str = Field(..., description="City name")
    country: str = Field(..., description="Country name")
    start_date: str = Field(..., description="Start date in ISO format (YYYY-MM-DD)")
    days: int = Field(7, description="Number of days to forecast")
```

**Implementation**

```python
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
```

**Backend API** is `src/core/apis/weather.py`

```python
from src.core.apis._core.openmeteo import OpenMeteoAPI

class WeatherAPI:
    def __init__(self):
        self.openmeteo = OpenMeteoAPI()

    def get_forecast(
        self,
        location: Location,
        start_date: date,
        days: int = 7
    ) -> List[WeatherForecast]:
        try:
            lat, lon = self._geocode_city(location)

            response = self.openmeteo.get_forecast(
                latitude=lat,
                longitude=lon,
                start_date=start_date,
                end_date=start_date + timedelta(days=days-1)
            )

            forecasts = self._parse_forecast(response, start_date, days)
            return forecasts

        except Exception as e:
            return self._mock_forecast(location, start_date, days)
```

**Open-Meteo integration** is `src/core/apis/_core/openmeteo.py`

```python
import httpx

class OpenMeteoAPI:
    BASE_URL = "https://api.open-meteo.com/v1/forecast"

    async def get_forecast(
        self,
        latitude: float,
        longitude: float,
        start_date: date,
        end_date: date
    ):
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max",
            "timezone": "auto"
        }

        async with httpx.AsyncClient() as client:
            response = await client.get(self.BASE_URL, params=params)
            response.raise_for_status()
            return response.json()
```

**Output format**

```
Weather forecast for Paris, France:
- 2025-03-15: Partly cloudy, 12.0°C
  Humidity: 65%, Precipitation: 30%
- 2025-03-16: Overcast, 11.0°C
  Humidity: 70%, Precipitation: 40%
...
```

### 4. Exchange rate tool

**Schema**

```python
class ExchangeRateInput(BaseModel):
    from_currency: str = Field(..., description="Source currency code (e.g., USD)")
    to_currency: str = Field(..., description="Target currency code (e.g., EUR)")
    amount: Optional[float] = Field(None, description="Amount to convert (optional)")
```

**Implementation**

```python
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
```

**Backend API** is `src/core/apis/exchange_rate.py`

```python
from src.core.apis._core.exchangerate import ExchangeRateAPIClient

class ExchangeRateAPI:
    def __init__(self):
        self.client = ExchangeRateAPIClient()

    def get_rate(self, from_currency: str, to_currency: str) -> ExchangeRateInfo:
        try:
            response = self.client.get_rates(base=from_currency)
            rate = response['rates'].get(to_currency)

            if not rate:
                raise ValueError(f"Currency {to_currency} not supported")

            return ExchangeRateInfo(
                from_currency=from_currency,
                to_currency=to_currency,
                rate=rate,
                timestamp=response['date']
            )

        except Exception as e:
            # Fallback to approximate rate
            return self._mock_rate(from_currency, to_currency)

    def convert(self, amount: float, from_currency: str, to_currency: str) -> float:
        rate_info = self.get_rate(from_currency, to_currency)
        return amount * rate_info.rate
```

**Output format**

```
Exchange rate: 1 GBP = 1.1850 EUR
100 GBP = 118.50 EUR
```

## Memory tools

### 5. Save user preference tool

**File** is `src/core/tools/memory_tool.py`

**Schema**

```python
class SavePreferenceInput(BaseModel):
    preference_type: str = Field(
        description="Type of preference (e.g., 'flight_class', 'hotel_rating', 'budget', 'interests', 'airline', 'hotel_chain')"
    )
    preference_value: str = Field(description="The preference value to save")
    description: Optional[str] = Field(
        default=None,
        description="Optional description of why this preference was noted"
    )
```

**Implementation**

```python
class SaveUserPreferenceTool(BaseTool):
    name: str = "save_user_preference"
    description: str = """Save a user preference for future trips. Use this when the user expresses a general preference.
    Examples:
    - "I always fly business class" -> save preference_type='flight_class', preference_value='business'
    - "I prefer 4-star hotels" -> save preference_type='hotel_rating', preference_value='4'
    - "I love museums and art galleries" -> save preference_type='interests', preference_value='museums,art'
    - "I only fly with Delta" -> save preference_type='airline', preference_value='Delta'
    """
    args_schema: Type[BaseModel] = SavePreferenceInput
    long_term_memory: any = None
    user_id: str = ""

    def _run(self, preference_type: str, preference_value: str, description: Optional[str] = None):
        try:
            self.long_term_memory.store_user_preference(
                self.user_id,
                preference_type,
                {
                    "value": preference_value,
                    "description": description
                }
            )
            return f"Saved preference: {preference_type} = {preference_value}"
        except Exception as e:
            return f"Error saving preference: {e}"
```

**Usage examples**

```python
# User: "I always fly business class"
save_user_preference(
    preference_type="flight_class",
    preference_value="business",
    description="User explicitly stated preference"
)

# User: "I prefer quiet boutique hotels"
save_user_preference(
    preference_type="hotel_type",
    preference_value="boutique",
    description="Prefers small, quiet accommodations"
)

# User: "I'm interested in art and history"
save_user_preference(
    preference_type="interests",
    preference_value="art,history,museums",
    description="Focus itinerary on cultural attractions"
)
```

### 6. Get user preference tool

**Schema**

```python
class GetPreferenceInput(BaseModel):
    preference_type: str = Field(
        description="Type of preference to retrieve (e.g., 'flight_class', 'hotel_rating', 'budget', 'interests')"
    )
```

**Implementation**

```python
class GetUserPreferenceTool(BaseTool):
    name: str = "get_user_preference"
    description: str = """Retrieve a previously saved user preference. Use this to check if the user has expressed preferences before.
    Returns the preference value if found, or None if not found."""
    args_schema: Type[BaseModel] = GetPreferenceInput
    long_term_memory: any = None
    user_id: str = ""

    def _run(self, preference_type: str):
        try:
            prefs = self.long_term_memory.get_user_preferences(self.user_id, limit=10)

            for pref in prefs:
                if pref.get('preference_type') == preference_type:
                    value = pref.get('preference_data', {}).get('value')
                    return f"User preference for {preference_type}: {value}"

            return f"No saved preference found for {preference_type}"

        except Exception as e:
            return f"Error getting preference: {e}"
```

**Usage examples**

```python
# Before selecting flight
get_user_preference("flight_class")
# Returns: "User preference for flight_class: business"

# Before recommending hotels
get_user_preference("hotel_rating")
# Returns: "User preference for hotel_rating: 4"

# Before planning activities
get_user_preference("interests")
# Returns: "User preference for interests: art,history,museums"
```

## Orchestration tools

### 7. Ask user tool

**File** is `src/core/tools/orchestration_tools.py`

**Schema**

```python
class AskUserInput(BaseModel):
    question: str = Field(description="The question to ask the user")
    context: Optional[str] = Field(
        default=None,
        description="Additional context about why you're asking"
    )
```

**Implementation**

```python
class AskUserTool(BaseTool):
    name: str = "ask_user"
    description: str = """Ask the user a question and wait for their response. Use this when you need information from the user.
    This will suspend execution and return control to the user interface."""
    args_schema: Type[BaseModel] = AskUserInput
    ask_callback: Optional[Callable[[str, Optional[str]], Any]] = None

    def _run(self, question: str, context: Optional[str] = None, **kwargs):
        if self.ask_callback:
            return self.ask_callback(question, context)
        return "No callback configured"

    async def _arun(self, question: str, context: Optional[str] = None, **kwargs):
        if self.ask_callback:
            return await self.ask_callback(question, context)
        return "No callback configured"
```

**Callback implementation** (varies by interface)

```python
# CLI callback
async def ask_user(question: str, context: str = None):
    print(f"\nAssistant: {question}\n")
    return await asyncio.to_thread(input, "You: ")

# REST API callback
async def ask_user(question: str, context: str = None):
    raise SuspendExecution(question, context)  # Suspends, returns to user

# Telegram callback
async def ask_user(question: str, context: str = None):
    await bot.send_message(chat_id, question)
    # Wait for next message...
```

### 8. Proceed tool

**Schema**

```python
class ProceedInput(BaseModel):
    next_agent: str = Field(
        description="Which agent to proceed to: 'research', 'planner', or 'complete'"
    )
    data: dict = Field(description="Data to pass to the next agent")
```

**Implementation**

```python
class ProceedTool(BaseTool):
    name: str = "proceed"
    description: str = """Proceed to the next stage of trip planning.
    Use this when you have all the information you need and are ready to move forward.

    Options for next_agent:
    - 'research': Start researching trip options (after gathering trip details)
    - 'planner': Create itinerary (after research is complete)
    - 'complete': Finalize the trip (after user approves itinerary)
    - 'restart': Start a new trip planning session (when user wants to plan a different trip)
    """
    args_schema: Type[BaseModel] = ProceedInput
    return_direct: bool = True

    def _run(self, next_agent: str, data: dict):
        return {"action": "proceed", "next_agent": next_agent, "data": data}
```

**Usage examples**

```python
# ConversationalAgent → ResearchAgent
proceed(
    next_agent="research",
    data={
        "origin_city": "London",
        "destination_city": "Paris",
        "start_date": "2025-03-15",
        "end_date": "2025-03-22",
        "travelers": 2,
        "budget": 3000
    }
)

# ResearchAgent → PlannerAgent
proceed(
    next_agent="planner",
    data={
        "flights": [...],
        "hotels": [...],
        "weather": [...],
        "exchange_rates": {...}
    }
)

# PlannerAgent → Restart
proceed(
    next_agent="restart",
    data={}
)
```

## Tool selection strategy

**ResearchAgent** uses all 8 tools and selects dynamically:

```python
# Agent decides based on trip requirements
if international_trip:
    get_exchange_rate(from_currency="GBP", to_currency="EUR")

if user_has_flight_preference:
    get_user_preference("flight_class")

# Always call these
search_flights(...)
search_hotels(...)
get_weather_forecast(...)

# Then proceed
proceed(next_agent="planner", data={...})
```

**Tool binding**

```python
# In ResearchAgent.__init__
self.tools = (
    get_all_tools() +           # 4 API tools
    self.memory_tool.get_tools() +  # 2 memory tools
    get_orchestration_tools(self.ask_callback)  # 2 orchestration tools
)

self.agent = create_react_agent(
    self.llm,
    self.tools,
    prompt=self.get_system_prompt()
)
```

## Error handling patterns

**API failures**

```python
def search_flights(...):
    try:
        return real_api_call(...)
    except APIError as e:
        if e.is_rate_limit():
            return mock_data_with_warning()
        elif e.is_timeout():
            retry_once()
        else:
            raise TravelAPIError(f"Flight search failed: {e}")
```

**Invalid input**

```python
# Pydantic catches at tool invocation
try:
    result = tool._run(invalid_date="not-a-date")
except ValidationError as e:
    return f"Invalid input: {e}"
```

**Network issues**

```python
async def api_call_with_retry(url, max_retries=3):
    for attempt in range(max_retries):
        try:
            return await httpx.get(url, timeout=10.0)
        except httpx.TimeoutException:
            if attempt == max_retries - 1:
                raise
            await asyncio.sleep(2 ** attempt)  # Exponential backoff
```

## Testing tools

**Unit test example**

```python
def test_flight_search_tool():
    tool = FlightSearchTool()
    result = tool._run(
        origin_city="London",
        origin_country="UK",
        destination_city="Paris",
        destination_country="France",
        departure_date="2025-03-15",
        return_date="2025-03-22",
        passengers=1,
        class_type="economy"
    )
    assert "Found" in result
    assert "flights" in result
```

**Mock API**

```python
class MockAmadeusAPI:
    def search_flights(self, **kwargs):
        return {
            "data": [
                {
                    "id": "1",
                    "price": {"total": "240.00"},
                    "itineraries": [...]
                }
            ]
        }
```
