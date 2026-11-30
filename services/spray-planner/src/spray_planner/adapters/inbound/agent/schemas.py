"""Argumentos das ferramentas, validados pelo Pydantic antes de chegar ao caso de uso.

Os limites aqui são só de formato (latitude existe, dias é positivo). Os limites de
negócio, como o horizonte máximo, são da configuração e o caso de uso os aplica.
"""

from pydantic import BaseModel, Field


class PointWindowsArgs(BaseModel):
    """Janelas de um ponto geográfico."""

    latitude: float = Field(ge=-90, le=90, description="Latitude em graus decimais.")
    longitude: float = Field(ge=-180, le=180, description="Longitude em graus decimais.")
    days: int = Field(ge=1, le=16, description="Dias à frente, contados a partir de agora.")
    rain_free_hours: int | None = Field(
        default=None,
        ge=0,
        le=72,
        description="Horas sem chuva que o produto exige após a aplicação, se o usuário disse.",
    )


class FieldWindowsArgs(BaseModel):
    """Janelas de um ou mais talhões do cadastro."""

    field_ids: list[str] = Field(
        min_length=1, description="Ids dos talhões (campo `id` devolvido por list_fields)."
    )
    days: int = Field(ge=1, le=16, description="Dias à frente, contados a partir de agora.")
    rain_free_hours: int | None = Field(
        default=None,
        ge=0,
        le=72,
        description="Horas sem chuva que o produto exige após a aplicação, se o usuário disse.",
    )


class ListFieldsArgs(BaseModel):
    """Filtros em texto livre; todos opcionais."""

    farm: str | None = Field(default=None, description="Nome ou id da fazenda.")
    crop: str | None = Field(default=None, description="Cultura, como o usuário falou (ex.: soja).")
    name: str | None = Field(default=None, description="Nome, bloco ou id do talhão (ex.: T3).")


class LastApplicationArgs(BaseModel):
    """Um talhão do cadastro."""

    field_id: str = Field(min_length=1, description="Id do talhão (campo `id` de list_fields).")


class MethodRecommendationArgs(BaseModel):
    """Um talhão do cadastro e o horizonte da indicação."""

    field_id: str = Field(min_length=1, description="Id do talhão (campo `id` de list_fields).")
    days: int = Field(ge=1, le=16, description="Dias à frente, contados a partir de agora.")
    rain_free_hours: int | None = Field(
        default=None,
        ge=0,
        le=72,
        description="Horas sem chuva que o produto exige após a aplicação, se o usuário disse.",
    )
