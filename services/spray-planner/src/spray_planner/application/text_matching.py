"""Comparação de texto tolerante a acento e maiúsculas, para filtros vindos de linguagem natural."""

import unicodedata


def fold(text: str) -> str:
    """Minúsculas, sem acento e sem espaços nas pontas ("Café Arábica" -> "cafe arabica")."""
    decomposed = unicodedata.normalize("NFKD", text.casefold().strip())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def matches(query: str | None, *candidates: str | None) -> bool:
    """Sem filtro, tudo casa; com filtro, basta um candidato conter o texto pedido."""
    if query is None or not query.strip():
        return True
    wanted = fold(query)
    return any(wanted in fold(candidate) for candidate in candidates if candidate)
