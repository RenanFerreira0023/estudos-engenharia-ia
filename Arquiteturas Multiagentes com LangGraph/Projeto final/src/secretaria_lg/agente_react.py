"""Seção 1 · o agente do bloco 1 reescrito como StateGraph (ReAct explícito).

Bloco 1:  create_agent(modelo, 11 ferramentas, system_prompt)  → loop escondido na biblioteca
Bloco 2:
    START → agente ──tools_condition──► tools (ToolNode, as mesmas 11) ─┐
              ▲                                                         │
              └─────────────────────────────────────────────────────────┘
            agente ──sem tool_call──► END

- Mesmas ferramentas e mesmo prompt do bloco 1 (importados, não copiados).
- Persistência entre execuções: checkpointer SQLite + thread_id "usuario:sessao".
- Histórico: o estado guarda TUDO; o LLM recebe só a janela recortada por `recortar_historico`.
"""

import sqlite3
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage, SystemMessage, trim_messages
from langchain_core.messages.utils import count_tokens_approximately
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from .base import criar_ferramentas_agenda, criar_modelo, montar_prompt_agenda

LIMITE_TOKENS_HISTORICO = 2500


class EstadoAgente(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def recortar_historico(mensagens: list[AnyMessage], max_tokens: int = LIMITE_TOKENS_HISTORICO) -> list[AnyMessage]:
    """Trimming: mantém as mensagens mais recentes que cabem em `max_tokens`.

    start_on="human" impede que a janela comece no meio de um par tool_call → ToolMessage
    (a OpenAI recusaria uma ToolMessage sem a AIMessage que a pediu).
    """
    return trim_messages(
        mensagens,
        max_tokens=max_tokens,
        strategy="last",
        token_counter=count_tokens_approximately,
        start_on="human",
        end_on=("human", "tool"),
    )


def abrir_checkpointer(caminho: Path) -> SqliteSaver:
    """Checkpointer em arquivo: a conversa sobrevive ao fim do processo."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    return SqliteSaver(sqlite3.connect(str(caminho), check_same_thread=False))


def config_thread(usuario_id: str, sessao: str) -> dict:
    return {"configurable": {"thread_id": f"{usuario_id}:{sessao}"}}


def construir_agente_react(caminho_banco, ctx, modelo=None, checkpointer=None, canal: str = "terminal",
                           max_tokens: int = LIMITE_TOKENS_HISTORICO, nome: str = "secretaria_react",
                           ferramentas=None, prompt: str | None = None):
    """Sem `ferramentas`/`prompt`, é o agente único do bloco 1. Com eles, vira um especialista (seção 2)."""
    ferramentas = ferramentas or criar_ferramentas_agenda(caminho_banco, ctx)
    llm = (modelo or criar_modelo()).bind_tools(ferramentas)
    sistema = SystemMessage(content=prompt or montar_prompt_agenda(ctx.usuario_id, canal))

    def agente(state: EstadoAgente) -> dict:
        janela = recortar_historico(state["messages"], max_tokens)
        resposta = llm.invoke([sistema] + janela)
        return {"messages": [resposta]}

    builder = StateGraph(EstadoAgente)
    builder.add_node("agente", agente)
    builder.add_node("tools", ToolNode(ferramentas))
    builder.add_edge(START, "agente")
    builder.add_conditional_edges("agente", tools_condition, {"tools": "tools", END: END})
    builder.add_edge("tools", "agente")
    return builder.compile(checkpointer=checkpointer, name=nome)


def ferramentas_chamadas(mensagens: list[AnyMessage]) -> list[str]:
    """Trajetória de ferramentas de um turno (na ordem)."""
    return [tc["name"] for m in mensagens for tc in (getattr(m, "tool_calls", None) or [])]
