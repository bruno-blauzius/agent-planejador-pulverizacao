"""Erros da camada de aplicação, que os adaptadores de entrada traduzem para o usuário."""


class PlanningRequestError(ValueError):
    """Pedido de planejamento inválido (coordenada fora da faixa, horizonte demais...)."""


class WeatherUnavailableError(RuntimeError):
    """A previsão do tempo não pôde ser obtida.

    Quem recebe este erro informa a falha ao usuário; nunca segue com dado inventado.
    """


class FieldNotFoundError(PlanningRequestError):
    """Talhão inexistente ou fora do alcance de quem pergunta."""

    def __init__(self, missing_ids: tuple[str, ...]) -> None:
        super().__init__(f"fields not found: {', '.join(missing_ids)}")
        self.missing_ids = missing_ids
