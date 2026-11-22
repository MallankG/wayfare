"""Fallback prices used when no live source answers. Always surfaced as `cost_is_estimate=True`.

Figures are USD; callers multiply by the USD→trip-currency rate.
"""

import math

# shortcut: rough country price levels (1.0 ≈ Italy). Replace with a cost-of-living dataset if accuracy matters.
COST_INDEX = {
    "CH": 1.6,
    "NO": 1.5,
    "IS": 1.6,
    "DK": 1.4,
    "GB": 1.3,
    "IE": 1.3,
    "US": 1.3,
    "CA": 1.15,
    "AU": 1.2,
    "NZ": 1.15,
    "SG": 1.3,
    "AE": 1.2,
    "FR": 1.15,
    "NL": 1.2,
    "BE": 1.15,
    "DE": 1.1,
    "AT": 1.1,
    "SE": 1.3,
    "FI": 1.25,
    "IT": 1.0,
    "JP": 1.0,
    "KR": 0.95,
    "ES": 0.9,
    "GR": 0.85,
    "PT": 0.8,
    "HR": 0.8,
    "CZ": 0.75,
    "PL": 0.7,
    "HU": 0.7,
    "CN": 0.7,
    "TR": 0.55,
    "MX": 0.6,
    "BR": 0.6,
    "AR": 0.55,
    "MA": 0.5,
    "TH": 0.5,
    "MY": 0.5,
    "ID": 0.45,
    "PH": 0.45,
    "VN": 0.4,
    "IN": 0.35,
    "EG": 0.35,
    "NP": 0.35,
    "LK": 0.4,
}
HOTEL_NIGHT_USD = {"budget": 70.0, "mid": 150.0, "luxury": 380.0}
MEAL_USD = {"budget": 14.0, "mid": 32.0, "luxury": 85.0}
TRANSIT_FARE_USD = 2.6


def index(country_code: str) -> float:
    return COST_INDEX.get(country_code, 1.0)


def taxi_usd(km: float, minutes: float, country_code: str) -> float:
    return round((4.0 + 1.6 * km + 0.35 * minutes) * index(country_code), 2)


def flight_usd(km: float, comfort: str) -> float:
    return round((60 + 0.11 * km) * (3.2 if comfort == "luxury" else 1.0), 2)


def flight_minutes(km: float) -> int:
    return round(40 + km / 780 * 60)


def rail_usd(km: float, country_code: str) -> float:
    return round(max(8.0, 0.14 * km) * index(country_code), 2)


def rooms_for(travellers: int) -> int:
    return max(1, math.ceil(travellers / 2))
