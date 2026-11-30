"""Leitura dos prompts versionados em `prompts/` (CLAUDE.md, regra 7 dos agentes)."""

from functools import cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).with_name("prompts")


@cache
def load_prompt(relative_path: str) -> str:
    """Conteúdo de `prompts/<relative_path>`, sem espaços nas pontas."""
    return (PROMPTS_DIR / relative_path).read_text(encoding="utf-8").strip()
