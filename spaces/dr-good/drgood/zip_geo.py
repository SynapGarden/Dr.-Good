# Copyright 2026 SynapGarden
# Licensed under the Apache License, Version 2.0.

"""US ZIP lookup and distance helpers for nearby trial listings."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

RADIUS_CHOICES = ("25 miles", "50 miles", "100 miles", "250 miles")
DEFAULT_RADIUS = "50 miles"
ZIP_PATTERN = re.compile(r"^(\d{5})(?:-\d{4})?$")
CENTROIDS = Path(__file__).resolve().parent.parent / "data" / "us_zip_centroids.csv"
EARTH_MILES = 3958.8


@dataclass(frozen=True)
class ZipArea:
    zip_code: str
    miles: int
    lat: float
    lon: float

    @property
    def geo_filter(self) -> str:
        return f"distance({self.lat:.6f},{self.lon:.6f},{self.miles}mi)"


def parse_zip(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    match = ZIP_PATTERN.fullmatch(value.strip())
    return match.group(1) if match else None


def parse_miles(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value in {25, 50, 100, 250}:
        return value
    if not isinstance(value, str):
        return None
    text = value.strip().lower().replace("miles", "").strip()
    if text.isdigit() and int(text) in {25, 50, 100, 250}:
        return int(text)
    return None


@lru_cache(maxsize=1)
def _centroids() -> dict[str, tuple[float, float]]:
    table: dict[str, tuple[float, float]] = {}
    if not CENTROIDS.is_file():
        return table
    for index, line in enumerate(CENTROIDS.read_text(encoding="utf-8").splitlines()):
        if index == 0 or not line.strip():
            continue
        zip_code, lat, lon = (part.strip() for part in line.split(",", 2))
        table[zip_code] = (float(lat), float(lon))
    return table


def lookup_zip(zip_code: str) -> tuple[float, float] | None:
    return _centroids().get(zip_code)


def resolve_zip_area(zip_value: object, miles_value: object) -> ZipArea | str:
    zip_code = parse_zip(zip_value)
    if zip_code is None:
        return "Enter a 5-digit US ZIP code."
    miles = parse_miles(miles_value) or parse_miles(DEFAULT_RADIUS)
    point = lookup_zip(zip_code)
    if point is None or miles is None:
        return "That ZIP code was not found."
    return ZipArea(zip_code, miles, point[0], point[1])


def as_zip_area(value: object) -> ZipArea | None:
    if isinstance(value, ZipArea):
        return value
    if isinstance(value, (tuple, list)) and len(value) == 4:
        zip_code, miles, lat, lon = value
        if (
            isinstance(zip_code, str)
            and parse_zip(zip_code) == zip_code
            and parse_miles(miles) == miles
            and isinstance(lat, (int, float))
            and isinstance(lon, (int, float))
        ):
            return ZipArea(zip_code, int(miles), float(lat), float(lon))
    return None


def miles_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    hav = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_MILES * math.asin(min(1.0, math.sqrt(hav)))


def site_miles(site: dict, area: ZipArea) -> float | None:
    point = site.get("geoPoint") if isinstance(site, dict) else None
    if isinstance(point, dict):
        lat, lon = point.get("lat"), point.get("lon")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
            return miles_between(area.lat, area.lon, float(lat), float(lon))
    zip_code = parse_zip(str(site.get("zip") or ""))
    if zip_code == area.zip_code:
        return 0.0
    if zip_code:
        found = lookup_zip(zip_code)
        if found:
            return miles_between(area.lat, area.lon, found[0], found[1])
    return None
