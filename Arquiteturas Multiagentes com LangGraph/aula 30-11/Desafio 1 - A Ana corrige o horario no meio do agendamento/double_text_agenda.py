"""Desafio 1 · A Ana corrige o horário no meio do agendamento (aula 30/11).

A Ana escreve "agende a visita ao cliente Alfa dia 25 às 14h" e, 0,9 s depois,
"não, às 15h". A ferramenta propor_horario demora 0,8 s. O que cada estratégia
de double-texting faz com a correção?

    Turno 1 (14h) ──► agente ──► propor_horario (0,8 s) ──► agente ──► fim
                         ▲ 0,9 s depois chega o Turno 2 (15h)
    refuse    : Turno 2 rejeitado          → fica a proposta das 14h
    queue     : Turno 2 espera na fila     → propostas das 14h e das 15h
    interrupt : Turno 1 cancelado + saneamento → só a proposta das 15h

Peças:
  - Grafo ReAct da etapa 1.1 (agente + ToolNode + MemorySaver), adaptado.
  - MultitaskAgentController da aula, copiado SEM mudanças (só o _log, omitido
    na apostila, foi reconstruído: guarda e imprime a linha).
  - simulate_double_text no estilo da aula, com uma thread limpa por estratégia.

Como rodar (a partir da raiz do repositório, com a .venv e OPENAI_API_KEY no .env):
    python "Arquiteturas Multiagentes com LangGraph/aula 30-11/Desafio 1 - A Ana corrige o horario no meio do agendamento/double_text_agenda.py"
"""

import asyncio
import re
import sys
import uuid
from typing import Annotated, Literal, TypedDict

from dotenv import find_dotenv, load_dotenv
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
load_dotenv(find_dotenv())

# ---------------------------------------------------------------------------
# Dados fictícios
# ---------------------------------------------------------------------------
AGENDA = {"25/12 14h": "livre", "25/12 15h": "livre"}

MSG_TURN_1 = "agende a visita ao cliente Alfa dia 25 às 14h"
MSG_TURN_2 = "não, às 15h"

# Registro, fora do grafo, das propostas que a ferramenta chegou a DEVOLVER.
# Só serve para a conferência: uma chamada cancelada no meio do sleep não entra.
PROPOSTAS_FEITAS: list[str] = []

# Sinal de que a ferramenta começou a rodar. Usado só na variante do interrupt
# que espera a AIMessage com tool_call estar salva antes de cortar.
FERRAMENTA_INICIOU = asyncio.Event()


def _normalizar(data_hora: str) -> str:
    """'25/12 15h', '25/12 às 15:00' ou '25/12 15' viram '25/12 15h'."""
    m = re.search(r"(\d{1,2})/(\d{1,2}).*?(\d{1,2})(?::00)?\s*h?", data_hora)
    if not m:
        return data_hora.strip()
    dia, mes, hora = m.groups()
    return f"{int(dia):02d}/{int(mes):02d} {int(hora)}h"


# ---------------------------------------------------------------------------
# 1) Grafo ReAct da etapa 1.1, adaptado (quote_corporate_trip → propor_horario)
# ---------------------------------------------------------------------------
@tool
async def propor_horario(data_hora: str) -> str:
    """Consulta a agenda e devolve uma PROPOSTA de visita. Não grava nada.

    data_hora: no formato 'DD/MM HHh', por exemplo '25/12 14h'.
    """
    FERRAMENTA_INICIOU.set()
    await asyncio.sleep(0.8)  # latência da consulta à agenda (como na aula)
    chave = _normalizar(data_hora)
    situacao = AGENDA.get(chave)
    if situacao is None:
        return f"Horário '{data_hora}' fora da agenda consultada."
    PROPOSTAS_FEITAS.append(chave)
    return f"Proposta: visita em {chave} (horário {situacao}). Aguardando confirmação; nada foi gravado."


class AgendaState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


agenda_tools = [propor_horario]
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
agenda_llm = llm.bind_tools(agenda_tools)


async def agenda_agent_node(state: AgendaState) -> dict:
    sys_msg = SystemMessage(
        content=(
            "Voce e a Secretaria de uma equipe e cuida da agenda de visitas. "
            "Sempre use a ferramenta propor_horario para o horario pedido na instrucao "
            "MAIS RECENTE do usuario. O mes e dezembro: use o formato 'DD/MM HHh', "
            "por exemplo '25/12 14h'. Voce so propoe; nunca diga que gravou. "
            "Responda em no maximo 2 frases curtas em portugues."
        )
    )
    response = await agenda_llm.ainvoke([sys_msg] + state["messages"])
    return {"messages": [response]}


def build_agenda_graph():
    builder = StateGraph(AgendaState)
    builder.add_node("agenda_agent", agenda_agent_node)
    builder.add_node("tools", ToolNode(agenda_tools))
    builder.add_edge(START, "agenda_agent")
    builder.add_conditional_edges("agenda_agent", tools_condition, {"tools": "tools", END: END})
    builder.add_edge("tools", "agenda_agent")
    return builder.compile(checkpointer=MemorySaver())


# ---------------------------------------------------------------------------
# 2) MultitaskAgentController da aula (sem mudanças; _log reconstruído)
# ---------------------------------------------------------------------------
class MultitaskAgentController:
    def __init__(self, graph):
        self.graph = graph
        self.active_tasks: dict[str, asyncio.Task] = {}
        self.queues: dict[str, asyncio.Queue] = {}
        self.locks: dict[str, asyncio.Lock] = {}
        self.event_log: list[str] = []

    def _log(self, line: str) -> None:  # reconstrução: omitido na apostila
        self.event_log.append(line)
        print(f"  {line}")

    def sanitize_dangling_tool_calls(self, thread_id: str) -> int:
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = self.graph.get_state(config)
        messages = snapshot.values.get("messages", [])
        if not messages:
            return 0
        answered_ids = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
        removals = []
        for msg in messages:
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                call_ids = {tc["id"] for tc in msg.tool_calls}
                if not call_ids.issubset(answered_ids):
                    removals.append(RemoveMessage(id=msg.id))
        if removals:
            self.graph.update_state(config, {"messages": removals})
            self._log(
                f"[Saneamento Defensivo] {len(removals)} AIMessage(s) com tool_call orfao "
                "removida(s) antes de reiniciar a thread."
            )
        return len(removals)

    async def _run_graph_turn(self, thread_id: str, user_text: str, label: str) -> str:
        config = {"configurable": {"thread_id": thread_id}}
        self._log(f"[{label}] Iniciando processamento na thread '{thread_id}'...")
        try:
            async for chunk in self.graph.astream(
                {"messages": [HumanMessage(content=user_text)]},
                config,
                stream_mode="updates",
            ):
                node_name = next(iter(chunk.keys()))
                self._log(f"[{label}] No concluido: {node_name}")
            final_msg = self.graph.get_state(config).values["messages"][-1].content
            self._log(f"[{label}] Concluido -> Resposta: {final_msg}")
            return final_msg
        except asyncio.CancelledError:
            self._log(f"[{label}] Execucao INTERROMPIDA/CANCELADA antes do fim!")
            raise

    async def submit(self, thread_id, user_text,
                     strategy: Literal["refuse", "handle_independently", "queue", "interrupt"],
                     label) -> dict:
        active = self.active_tasks.get(thread_id)
        is_busy = active is not None and not active.done()
        # 1. REFUSE: rejeita se houver execucao ativa na thread
        if strategy == "refuse" and is_busy:
            self._log(f"[{label}] REJEITADO (estrategia='refuse'): thread '{thread_id}' ocupada.")
            return {"status": "rejected", "thread_id": thread_id, "response": "Thread ocupada. Tente novamente."}
        # 2. HANDLE INDEPENDENTLY: isola o novo pedido em uma nova thread_id
        if strategy == "handle_independently" and is_busy:
            new_thread = f"{thread_id}-indep-{uuid.uuid4().hex[:4]}"
            self._log(f"[{label}] Isolado em nova thread independente '{new_thread}'.")
            task = asyncio.create_task(self._run_graph_turn(new_thread, user_text, label))
            self.active_tasks[new_thread] = task
            res = await task
            return {"status": "completed_independent", "thread_id": new_thread, "response": res}
        # 3. QUEUE: serializa turnos via lock mantendo ordem FIFO
        if strategy == "queue":
            lock = self.locks.setdefault(thread_id, asyncio.Lock())
            if lock.locked():
                self._log(f"[{label}] ENFILEIRADO aguardando conclusao do turno anterior...")
            async with lock:
                res = await self._run_graph_turn(thread_id, user_text, label)
                return {"status": "completed_queued", "thread_id": thread_id, "response": res}
        # 4. INTERRUPT: cancela task em andamento, saneia estado orfao e processa novo input
        if strategy == "interrupt" and is_busy:
            self._log(f"[{label}] Acionando INTERRUPT na task ativa da thread '{thread_id}'...")
            active.cancel()
            try:
                await active
            except asyncio.CancelledError:
                pass
            self.sanitize_dangling_tool_calls(thread_id)
        # Execucao direta (thread livre ou recem-interrompida)
        task = asyncio.create_task(self._run_graph_turn(thread_id, user_text, label))
        self.active_tasks[thread_id] = task
        res = await task
        return {"status": "completed", "thread_id": thread_id, "response": res}


# ---------------------------------------------------------------------------
# 3) Inspeção do estado salvo (get_state)
# ---------------------------------------------------------------------------
def tool_calls_orfaos(graph, thread_id: str) -> list[str]:
    """Ids de tool_call pedidos por alguma AIMessage e sem ToolMessage de resposta."""
    msgs = graph.get_state({"configurable": {"thread_id": thread_id}}).values.get("messages", [])
    respondidos = {m.tool_call_id for m in msgs if isinstance(m, ToolMessage)}
    pedidos = [tc["id"] for m in msgs if isinstance(m, AIMessage) for tc in (m.tool_calls or [])]
    return [i for i in pedidos if i not in respondidos]


def imprimir_historico(graph, thread_id: str) -> None:
    msgs = graph.get_state({"configurable": {"thread_id": thread_id}}).values.get("messages", [])
    print(f"  Estado salvo da thread '{thread_id}' ({len(msgs)} mensagens):")
    for i, m in enumerate(msgs, 1):
        if isinstance(m, AIMessage) and m.tool_calls:
            texto = "tool_calls=" + ", ".join(f"{tc['name']}({tc['args']})" for tc in m.tool_calls)
        else:
            texto = str(m.content)
        print(f"    {i}. {type(m).__name__:<12} {texto[:100]}")


def removidas_pelo_saneamento(controller: MultitaskAgentController) -> int:
    """O submit descarta o retorno do saneamento; o número fica na linha do log."""
    for linha in controller.event_log:
        m = re.search(r"\[Saneamento Defensivo\] (\d+)", linha)
        if m:
            return int(m.group(1))
    return 0


# ---------------------------------------------------------------------------
# 4) Turno simples e simulação de double-texting
# ---------------------------------------------------------------------------
async def turno_simples() -> dict:
    PROPOSTAS_FEITAS.clear()
    print("\n" + "=" * 70 + "\nTURNO SIMPLES (sem concorrência)\n" + "=" * 70)
    controller = MultitaskAgentController(build_agenda_graph())
    res = await controller.submit("agenda-simples", MSG_TURN_1, strategy="refuse", label="Turno único (14h)")
    return {"status": res["status"], "propostas": list(PROPOSTAS_FEITAS), "resposta": res["response"]}


async def simulate_double_text(strategy: Literal["refuse", "queue", "interrupt"],
                               gatilho: Literal["tempo", "ferramenta"] = "tempo") -> dict:
    """gatilho='tempo': Turno 2 chega 0,9 s depois (como na aula).
    gatilho='ferramenta': Turno 2 chega quando propor_horario já começou, ou seja,
    com a AIMessage de tool_call já salva no checkpoint e ainda sem resposta."""
    PROPOSTAS_FEITAS.clear()
    FERRAMENTA_INICIOU.clear()
    titulo = strategy.upper() + (" (Turno 2 durante a ferramenta)" if gatilho == "ferramenta" else "")
    print("\n" + "=" * 70 + f"\nESTRATEGIA: {titulo}\n" + "=" * 70)
    local_graph = build_agenda_graph()
    controller = MultitaskAgentController(local_graph)
    thread_id = f"agenda-{strategy}" + ("-ferramenta" if gatilho == "ferramenta" else "")

    task_1 = asyncio.create_task(
        controller.submit(thread_id, MSG_TURN_1, strategy=strategy, label="Turno 1 (14h)")
    )
    if gatilho == "tempo":
        await asyncio.sleep(0.9)  # a correção chega enquanto o Turno 1 ainda trabalha
    else:
        await FERRAMENTA_INICIOU.wait()
        await asyncio.sleep(0.1)  # dentro dos 0,8 s da ferramenta
    task_2 = asyncio.create_task(
        controller.submit(thread_id, MSG_TURN_2, strategy=strategy, label="Turno 2 (15h)")
    )
    results = await asyncio.gather(task_1, task_2, return_exceptions=True)

    def status(r) -> str:
        if isinstance(r, asyncio.CancelledError):
            return "cancelled"
        if isinstance(r, BaseException):
            return f"erro: {r!r}"
        return r["status"]

    final = local_graph.get_state({"configurable": {"thread_id": thread_id}}).values["messages"][-1].content
    linha = {
        "estrategia": strategy + ("*" if gatilho == "ferramenta" else ""),
        "turno_1": status(results[0]),
        "turno_2": status(results[1]),
        "propostas": list(PROPOSTAS_FEITAS),
        "resposta_final": final,
        "orfaos": tool_calls_orfaos(local_graph, thread_id),
        "removidas": removidas_pelo_saneamento(controller),
        "log": list(controller.event_log),
    }
    if strategy == "interrupt":
        print()
        imprimir_historico(local_graph, thread_id)
        print(f"  Mensagens removidas pelo saneamento: {linha['removidas']}")
        print(f"  tool_calls órfãos no estado final: {linha['orfaos'] or 'nenhum'}")
    return linha


def proposta_final(linha: dict) -> str:
    return linha["propostas"][-1] if linha["propostas"] else "-"


async def main() -> int:
    simples = await turno_simples()
    linhas = [await simulate_double_text(s) for s in ("refuse", "queue", "interrupt")]
    linhas.append(await simulate_double_text("interrupt", gatilho="ferramenta"))

    print("\n" + "=" * 70 + "\nQUADRO COMPARATIVO\n" + "=" * 70)
    print(f"{'estratégia':<11}| {'turno 1':<17}| {'turno 2':<17}| {'propostas geradas':<24}| final")
    for ln in linhas:
        print(f"{ln['estrategia']:<11}| {ln['turno_1']:<17}| {ln['turno_2']:<17}| "
              f"{', '.join(ln['propostas']) or '-':<24}| {proposta_final(ln)}")
    print("* Turno 2 disparado durante a ferramenta, e não aos 0,9 s.")
    print("Mensagens removidas pelo saneamento: "
          + ", ".join(f"{ln['estrategia']} = {ln['removidas']}" for ln in linhas if "interrupt" in ln["estrategia"]))

    r, q, i, i2 = linhas
    checks = [
        ("simples: completa com a proposta das 14h", simples["status"] == "completed" and simples["propostas"] == ["25/12 14h"]),
        ("refuse: Turno 2 rejeitado", r["turno_2"] == "rejected"),
        ("refuse: termina com 14h (correção perdida)", r["propostas"] == ["25/12 14h"]),
        ("queue: os dois turnos completam", q["turno_1"] == q["turno_2"] == "completed_queued"),
        ("queue: gera 14h e depois 15h", q["propostas"] == ["25/12 14h", "25/12 15h"]),
        ("interrupt: Turno 1 cancelado, Turno 2 completo", (i["turno_1"], i["turno_2"]) == ("cancelled", "completed")),
        ("interrupt: gera só a proposta das 15h", i["propostas"] == ["25/12 15h"]),
        ("interrupt: nenhum tool_call órfão no estado salvo", i["orfaos"] == []),
        ("interrupt*: gera só a proposta das 15h", i2["propostas"] == ["25/12 15h"]),
        ("interrupt*: saneamento removeu 1 AIMessage órfã", i2["removidas"] == 1),
        ("interrupt*: nenhum tool_call órfão no estado salvo", i2["orfaos"] == []),
    ]
    print("\nVerificações:")
    for nome, ok in checks:
        print(f"  [{'OK' if ok else 'FALHOU'}] {nome}")
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
