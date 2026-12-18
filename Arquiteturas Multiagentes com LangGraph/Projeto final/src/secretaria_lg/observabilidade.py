"""Liga o tracing do LangSmith a partir do .env, sem imprimir a chave.

O LangChain e o LangGraph mandam traces sozinhos quando LANGSMITH_TRACING=true e LANGSMITH_API_KEY estão no ambiente.
Os scripts da v2 leem o .env com `dotenv_values` (só a chave da OpenAI), então o LangSmith ficava desligado: esta
função copia as variáveis do LangSmith para o ambiente e liga o tracing de forma explícita.

Só vai para o LangSmith o que está no prompt: dados fictícios, e CPF/telefone já mascarados na entrada
(`entrada_do_usuario`).
"""

import os

from .base import RAIZ_CURSO, RAIZ_PROJETO

VARIAVEIS = ("LANGSMITH_API_KEY", "LANGSMITH_PROJECT", "LANGSMITH_ENDPOINT")
PROJETO_PADRAO = "secretaria-ia"


def ligar_langsmith(projeto: str | None = None) -> str | None:
    """Devolve o nome do projeto do LangSmith, ou None se não houver chave (aí nada é enviado)."""
    from dotenv import dotenv_values

    for arquivo in (RAIZ_PROJETO / ".env", RAIZ_CURSO / ".env"):
        if arquivo.is_file():
            for nome, valor in dotenv_values(arquivo, encoding="utf-8").items():
                if nome in VARIAVEIS and valor and not os.environ.get(nome):
                    os.environ[nome] = valor
    if not os.environ.get("LANGSMITH_API_KEY"):
        os.environ["LANGSMITH_TRACING"] = "false"
        return None
    os.environ["LANGSMITH_TRACING"] = "true"
    if projeto:
        os.environ["LANGSMITH_PROJECT"] = projeto
    os.environ.setdefault("LANGSMITH_PROJECT", PROJETO_PADRAO)
    return os.environ["LANGSMITH_PROJECT"]
