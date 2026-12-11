"""Seção 1 · arquitetura alternativa: Plan-and-Execute (adaptado do desafio da aula 18/11).

    START → planejar → executar → replanejar ──(falta etapa)──► executar
                          │                 └──(completo ou limite)──► END
                          └─ executor = o MESMO ReAct em grafo (agente_react), uma etapa por vez

Diferença para o ReAct: o plano é explícito e fica no estado (dá para inspecionar,
pausar e auditar), mas cada etapa custa chamadas extras ao LLM (planner e replanner).
"""

import operator
from typing import Annotated, Optional, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from .agente_react import construir_agente_react, ferramentas_chamadas
from .base import criar_ferramentas_agenda, criar_modelo


class PlanSchema(BaseModel):
    """Plano ordenado de etapas para resolver o pedido."""
    steps: list[str] = Field(description="Etapas curtas, atômicas e verificáveis, na ordem de execução.")


class ReplanDecision(BaseModel):
    """Decisão do replanejador depois de ver o que já foi feito."""
    is_complete: bool = Field(description="True se já dá para responder ao pedido (inclusive se uma etapa "
                                          "mostrou que ele não pode ser atendido).")
    updated_remaining_steps: list[str] = Field(description="Se is_complete=False, só as etapas que AINDA "
                                                           "faltam. Se True, lista vazia.")
    final_response: Optional[str] = Field(default=None, description="Se is_complete=True, a resposta final "
                                          "ao usuário, só com fatos e IDs vindos das etapas.")


class EstadoPlanExecute(TypedDict):
    objetivo: str
    plano: list[str]
    passos_feitos: Annotated[list[tuple[str, str]], operator.add]
    ferramentas: Annotated[list[str], operator.add]
    resposta_final: str
    rodada: int
    max_rodadas: int


def _catalogo(ferramentas) -> str:
    return "\n".join(f"- {f.name}: {f.description}" for f in ferramentas)


def construir_plan_execute(caminho_banco, ctx, modelo=None, max_rodadas: int = 6):
    modelo = modelo or criar_modelo()
    planner = modelo.with_structured_output(PlanSchema)
    replanner = modelo.with_structured_output(ReplanDecision)
    executor = construir_agente_react(caminho_banco, ctx, modelo=modelo, nome="executor_etapa")
    catalogo = _catalogo(criar_ferramentas_agenda(caminho_banco, ctx))

    sistema_planner = SystemMessage(content=(
        "Você planeja o atendimento da Secretária IA de uma equipe. Divida o pedido em poucas etapas "
        "(no máximo 5), cada uma resolvível com uma ou duas destas ferramentas:\n" + catalogo + "\n"
        "Não inclua etapas de confirmação ou gravação: a Secretária só consulta e propõe. "
        "Não invente IDs: se um ID depende de uma consulta, a etapa diz 'usar o ID encontrado na etapa anterior'."))

    def planejar(state: EstadoPlanExecute) -> dict:
        plano = planner.invoke([sistema_planner, HumanMessage(content=state["objetivo"])])
        return {"plano": plano.steps, "rodada": 0}

    def executar(state: EstadoPlanExecute) -> dict:
        etapa = state["plano"][0]
        feito = "\n".join(f"- {e} → {r}" for e, r in state["passos_feitos"]) or "(nenhuma)"
        pedido = (f"Pedido original do usuário: {state['objetivo']}\n"
                  f"Etapas já concluídas e resultados:\n{feito}\n\n"
                  f"SUA TAREFA ATUAL: '{etapa}'. Resolva só esta etapa e relate o resultado com IDs, "
                  "datas e números exatos devolvidos pelas ferramentas.")
        saida = executor.invoke({"messages": [HumanMessage(content=pedido)]})
        return {"passos_feitos": [(etapa, saida["messages"][-1].content)],
                "ferramentas": ferramentas_chamadas(saida["messages"]),
                "plano": state["plano"][1:], "rodada": state["rodada"] + 1}

    def replanejar(state: EstadoPlanExecute) -> dict:
        feito = "\n".join(f"- {e} → {r}" for e, r in state["passos_feitos"])
        if state["rodada"] >= state["max_rodadas"]:
            return {"resposta_final": "Parei por segurança após o limite de etapas. Feito até aqui:\n" + feito,
                    "plano": []}
        decisao = replanner.invoke([
            SystemMessage(content="Você revisa o progresso do plano da Secretária IA."),
            HumanMessage(content=(f"Pedido: {state['objetivo']}\n\nEtapas concluídas (passos_feitos):\n{feito}\n\n"
                                  f"Etapas que restavam na fila:\n{state['plano']}\n\n"
                                  "Decida se já dá para responder. Uma proposta pendente NÃO é reserva confirmada."))])
        if decisao.is_complete and decisao.final_response:
            return {"resposta_final": decisao.final_response, "plano": []}
        if not decisao.is_complete and decisao.updated_remaining_steps:
            return {"plano": decisao.updated_remaining_steps}
        # Correção de falha real (06/12): o replanejador devolveu "incompleto" com a fila vazia,
        # e o grafo terminava sem resposta. Sem etapas restantes, sintetiza a resposta do que foi feito.
        sintese = modelo.invoke([
            SystemMessage(content="Você é a Secretária IA. Responda em até 4 frases, só com fatos e IDs das "
                                  "etapas. Proposta pendente não é reserva confirmada."),
            HumanMessage(content=f"Pedido: {state['objetivo']}\n\nO que foi feito:\n{feito}")])
        return {"resposta_final": sintese.content, "plano": []}

    def continuar(state: EstadoPlanExecute) -> str:
        return END if state.get("resposta_final") or not state["plano"] else "executar"

    builder = StateGraph(EstadoPlanExecute)
    builder.add_node("planejar", planejar)
    builder.add_node("executar", executar)
    builder.add_node("replanejar", replanejar)
    builder.add_edge(START, "planejar")
    builder.add_edge("planejar", "executar")
    builder.add_edge("executar", "replanejar")
    builder.add_conditional_edges("replanejar", continuar, {"executar": "executar", END: END})
    return builder.compile(name="secretaria_plan_execute")


def estado_inicial(objetivo: str, max_rodadas: int = 6) -> dict:
    return {"objetivo": objetivo, "plano": [], "passos_feitos": [], "ferramentas": [],
            "resposta_final": "", "rodada": 0, "max_rodadas": max_rodadas}
