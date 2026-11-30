"""Weather via Open-Meteo (free, no API key)."""

import httpx

from . import config
from .models import Weather

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# WMO weather codes -> short text
WMO = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "rain showers", 81: "rain showers", 82: "violent rain showers",
    85: "snow showers", 86: "snow showers", 95: "thunderstorm", 96: "thunderstorm", 99: "thunderstorm",
}


class WeatherError(RuntimeError):
    pass


def temp_band(w: Weather) -> str:
    """Map feels-like temperature to a saved-outfit band (thresholds in °F)."""
    f = w.feels_like if w.unit == "°F" else w.feels_like * 9 / 5 + 32
    if f < 40:
        return "freezing"
    if f < 55:
        return "cold"
    if f < 70:
        return "mild"
    if f < 85:
        return "warm"
    return "hot"


WET_WORDS = ("rain", "drizzle", "shower", "thunder", "snow")


def is_rainy(w: Weather) -> bool:
    return w.rain_chance >= 50 or any(word in w.summary for word in WET_WORDS)


def parse_forecast(city: str, unit: str, data: dict) -> Weather:
    cur, daily = data["current"], data["daily"]
    return Weather(
        city=city,
        unit="°F" if unit == "fahrenheit" else "°C",
        current=cur["temperature_2m"],
        feels_like=cur["apparent_temperature"],
        high=daily["temperature_2m_max"][0],
        low=daily["temperature_2m_min"][0],
        rain_chance=daily["precipitation_probability_max"][0] or 0,
        wind=cur["wind_speed_10m"],
        summary=WMO.get(cur["weather_code"], "unknown"),
    )


def get_weather(city: str, unit: str = config.TEMP_UNIT) -> Weather:
    try:
        with httpx.Client(timeout=10) as http:
            geo = http.get(GEOCODE_URL, params={"name": city, "count": 1}).raise_for_status().json()
            results = geo.get("results")
            if not results:
                raise WeatherError(f"Couldn't find a city called '{city}'")
            place = results[0]
            forecast = http.get(FORECAST_URL, params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "temperature_unit": unit,
                "wind_speed_unit": "mph" if unit == "fahrenheit" else "kmh",
                "timezone": "auto",
                "forecast_days": 1,
            }).raise_for_status().json()
    except httpx.HTTPError as e:
        raise WeatherError(f"Weather service unavailable: {e}") from e

    label = ", ".join(p for p in (place.get("name"), place.get("country_code")) if p)
    return parse_forecast(label, unit, forecast)
