"""Ponto geográfico em graus decimais (WGS 84)."""

from dataclasses import dataclass

LATITUDE_LIMIT = 90.0
LONGITUDE_LIMIT = 180.0


@dataclass(frozen=True)
class Coordinates:
    """Latitude e longitude validadas no construtor."""

    latitude: float
    longitude: float

    def __post_init__(self) -> None:
        if not -LATITUDE_LIMIT <= self.latitude <= LATITUDE_LIMIT:
            raise ValueError(f"latitude out of range: {self.latitude}")
        if not -LONGITUDE_LIMIT <= self.longitude <= LONGITUDE_LIMIT:
            raise ValueError(f"longitude out of range: {self.longitude}")
