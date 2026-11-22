"""Open-Meteo (weather + the city's UTC offset) and Frankfurter (FX)."""

from datetime import date, timedelta

from agents.schemas import Weather
from agents.tools.http import Http

_WMO = {
    0: "Clear",
    1: "Mostly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Fog",
    51: "Drizzle",
    53: "Drizzle",
    55: "Drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    71: "Snow",
    73: "Snow",
    75: "Heavy snow",
    80: "Showers",
    81: "Showers",
    82: "Heavy showers",
    95: "Thunderstorm",
    96: "Thunderstorm",
    99: "Thunderstorm",
}


async def forecast(http: Http, lat: float, lng: float, days: list[date]) -> tuple[int, dict[date, Weather]]:
    """Return (utc_offset_seconds, weather by day). Forecasts only exist ~16 days ahead; later days get none."""
    horizon = date.today() + timedelta(days=15)
    wanted = [d for d in days if date.today() <= d <= horizon]
    params: dict = {
        "latitude": lat,
        "longitude": lng,
        "timezone": "auto",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    }
    if wanted:
        params |= {"start_date": min(wanted).isoformat(), "end_date": max(wanted).isoformat()}
    else:
        params["forecast_days"] = 1
    data = await http.request("GET", "https://api.open-meteo.com/v1/forecast", params=params, ttl=3 * 3600)
    # shortcut: today's offset is reused for the whole trip, so a DST switch mid-trip is off by an hour.
    offset = int(data.get("utc_offset_seconds", 0))
    out: dict[date, Weather] = {}
    if wanted:
        d = data["daily"]
        for i, day in enumerate(d["time"]):
            out[date.fromisoformat(day)] = Weather(
                summary=_WMO.get(d["weather_code"][i], "Mixed"),
                t_max=d["temperature_2m_max"][i],
                t_min=d["temperature_2m_min"][i],
                rain_prob=d["precipitation_probability_max"][i],
            )
    return offset, out


async def fx_rate(http: Http, src: str, dst: str) -> float:
    """Multiply an amount in `src` by this to get `dst`. Raises for currencies the ECB doesn't publish."""
    if src == dst:
        return 1.0
    data = await http.request(
        "GET", "https://api.frankfurter.dev/v1/latest", params={"base": src, "symbols": dst}, ttl=12 * 3600
    )
    return float(data["rates"][dst])
