from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class Location(BaseModel):
    city: str
    country: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class DateRange(BaseModel):
    start_date: date
    end_date: date


class Flight(BaseModel):
    flight_number: str
    airline: str
    departure: Location
    arrival: Location
    departure_time: datetime
    arrival_time: datetime
    price: float
    currency: str
    class_type: str = Field(default="economy")


class Hotel(BaseModel):
    name: str
    location: Location
    check_in: date
    check_out: date
    price_per_night: float
    currency: str
    rating: float = Field(ge=0, le=5)
    amenities: List[str] = Field(default_factory=list)


class Weather(BaseModel):
    location: Location
    date: date
    temperature_celsius: float
    condition: str
    humidity: int
    precipitation_probability: int


class PointOfInterest(BaseModel):
    name: str
    location: Location
    category: str
    rating: Optional[float] = Field(None, ge=0, le=5)
    description: Optional[str] = None
    estimated_duration_hours: Optional[float] = None


class ExchangeRate(BaseModel):
    from_currency: str
    to_currency: str
    rate: float
    timestamp: datetime


class TripPreferences(BaseModel):
    budget: float
    currency: str
    preferred_flight_class: str = Field(default="economy")
    preferred_hotel_rating: float = Field(default=3.0, ge=0, le=5)
    interests: List[str] = Field(default_factory=list)
    dietary_restrictions: List[str] = Field(default_factory=list)
    accessibility_needs: List[str] = Field(default_factory=list)


class TripRequest(BaseModel):
    origin: Location
    destination: Location
    date_range: DateRange
    travelers: int = Field(default=1, ge=1)
    preferences: Optional[TripPreferences] = None


class Itinerary(BaseModel):
    trip_id: str
    request: TripRequest
    flights: List[Flight]
    hotels: List[Hotel]
    activities: List[PointOfInterest]
    total_cost: float
    currency: str
    weather_forecast: List[Weather]
    created_at: datetime = Field(default_factory=datetime.now)


class UserFeedback(BaseModel):
    trip_id: str
    rating: int = Field(ge=1, le=5)
    comments: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.now)


class AgentMessage(BaseModel):
    role: str
    content: str
    timestamp: datetime = Field(default_factory=datetime.now)
    metadata: Optional[dict] = None
