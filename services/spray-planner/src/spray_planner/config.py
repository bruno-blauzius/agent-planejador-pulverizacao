"""Configuração do serviço lida de variáveis de ambiente (prefixo SPRAY_PLANNER_).

Os limites agronômicos são configuração, não constantes do código; a origem e o peso de
cada valor padrão estão em docs/dominio/condicoes-pulverizacao.md (seção 10.5) e no
ADR 0024.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração externa, usada apenas pela raiz de composição."""

    model_config = SettingsConfigDict(env_prefix="SPRAY_PLANNER_", extra="ignore")

    log_level: str = "INFO"
    # URL da API Go (dona de talhões e aplicações); ainda não é consumida.
    api_base_url: str = "http://api:8080"
    port: int = 8000

    # Modelo do agente no formato do init_chat_model do LangChain ("<provedor>:<modelo>");
    # a chave do provedor vem da variável dele (ex.: OPENAI_API_KEY), nunca daqui.
    llm_model: str = "openai:gpt-4.1-mini"

    # Previsão do tempo (Open-Meteo).
    weather_base_url: str = "https://api.open-meteo.com"
    weather_timeout_seconds: float = 10.0

    # Delta T, em °C [Referência: GRDC].
    delta_t_ideal_min_c: float = 2.0
    delta_t_ideal_max_c: float = 8.0
    delta_t_marginal_max_c: float = 10.0
    delta_t_restricted_max_c: float = 12.0

    # Vento a 10 m, em km/h [Referência: recomendação geral BR]; rajada [Heurística].
    wind_min_kmh: float = 3.0
    wind_max_kmh: float = 10.0
    gust_max_kmh: float = 25.0

    # Chuva [Heurística]: volume que bloqueia e probabilidades que bloqueiam ou rebaixam.
    rain_block_mm: float = 0.2
    rain_block_probability_pct: float = 60.0
    rain_attention_probability_pct: float = 30.0

    # Período sem chuva após aplicar, quando o produto não informa [Referência: Embrapa].
    default_rain_free_hours: int = 4
    max_rain_free_hours: int = 48

    # Tamanho do pedido e da resposta da ferramenta.
    max_forecast_days: int = 5
    max_windows: int = 8

    # Vários talhões: limite por pedido e célula de previsão compartilhada (graus; a mesma
    # granularidade do cache de clima da API, ADR 0022).
    max_fields_per_request: int = 10
    forecast_cell_degrees: float = 0.01
