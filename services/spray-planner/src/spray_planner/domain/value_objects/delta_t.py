"""Delta T: diferença entre a temperatura de bulbo seco e a de bulbo úmido, em °C."""

import math
from dataclasses import dataclass

MIN_RELATIVE_HUMIDITY = 0.0
MAX_RELATIVE_HUMIDITY = 100.0


@dataclass(frozen=True)
class DeltaT:
    """Potencial de evaporação do ar; nunca negativo (bulbo úmido ≤ bulbo seco)."""

    celsius: float

    def __post_init__(self) -> None:
        if self.celsius < 0:
            raise ValueError(f"delta T cannot be negative: {self.celsius}")

    @classmethod
    def from_wet_bulb(cls, dry_bulb_celsius: float, wet_bulb_celsius: float) -> "DeltaT":
        """Delta T a partir das duas temperaturas (ex.: `wet_bulb_temperature_2m` da previsão).

        Diferenças negativas mínimas vêm de arredondamento do provedor com o ar saturado;
        por isso viram zero em vez de erro.
        """
        return cls(max(dry_bulb_celsius - wet_bulb_celsius, 0.0))

    @classmethod
    def from_temperature_and_humidity(
        cls, dry_bulb_celsius: float, relative_humidity_pct: float
    ) -> "DeltaT":
        """Delta T pela fórmula de Stull (2011), para fontes que só têm temperatura e UR.

        Válida para UR entre 5% e 99% e temperatura entre -20 °C e 50 °C; fora disso o
        erro cresce, mas continua sendo a melhor estimativa disponível sem bulbo úmido.
        """
        if not MIN_RELATIVE_HUMIDITY <= relative_humidity_pct <= MAX_RELATIVE_HUMIDITY:
            raise ValueError(f"relative humidity out of range: {relative_humidity_pct}")
        t, rh = dry_bulb_celsius, relative_humidity_pct
        wet_bulb = (
            t * math.atan(0.151977 * math.sqrt(rh + 8.313659))
            + math.atan(t + rh)
            - math.atan(rh - 1.676331)
            + 0.00391838 * rh**1.5 * math.atan(0.023101 * rh)
            - 4.686035
        )
        return cls.from_wet_bulb(t, wet_bulb)
