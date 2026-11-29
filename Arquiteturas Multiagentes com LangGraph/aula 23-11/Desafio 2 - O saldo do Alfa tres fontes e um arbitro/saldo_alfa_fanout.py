"""Desafio 2 · O saldo do Alfa: três fontes em paralelo e um árbitro (aula 23/11).

Fan-out / fan-in com envelopes na memória episódica:

    START -+-> agente_mensagens  -+
           +-> agente_financeiro -+-> detectar_conflito --(Command)--> responder -> END
           +-> agente_agenda     -+            |                        ^
                                               +--> arbitro --(Command)-+
                                                       +--> escalonar_humano --> responder

Tudo em Python puro (dados fixos, sem LLM): o resultado é determinístico.

Como rodar (a partir da raiz do repositório, com a .venv):
    python "Arquiteturas Multiagentes com LangGraph/aula 23-11/Desafio 2 - O saldo do Alfa tres fontes e um arbitro/saldo_alfa_fanout.py"
    ... saldo_alfa_fanout.py --mensagens 10500   # um cenário com o valor que você escolher
"""

import operator
import sys
from datetime import datetime, timezone
from typing import Annotated, Any, Literal, TypedDict

from langgraph.errors import InvalidUpdateError
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import BaseModel, Field

# Regras (escolhas minhas, justificadas no README)
LIMITE_CONFLITO = 0.10       # até 10% de diferença = menção aproximada; acima = divergência real
CONFIANCA_FINANCEIRO = 0.90  # dado confirmado no financeiro é a fonte mais forte
LIMIAR_HUMANO = 0.75         # abaixo disso o árbitro não decide sozinho

# Dados fictícios
FINANCEIRO = {"orcamento": 10000.0, "pagamentos_confirmados": 2000.0}
AGENDA = {"proxima_visita": "02/12 às 10h", "tipo": "cobrança"}


# 1) Protocolo: envelope tipado
class Envelope(BaseModel):
    """Envelope padronizado trocado entre especialistas e gravado na memória episódica."""
    sender: str
    recipient: str
    task_id: str
    status: Literal["pending", "running", "done", "error"]
    payload: dict[str, Any]
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# 2) Estado
class SaldoState(TypedDict):
    projeto: str
    task_id: str
    orcamento_mensagens: float  # parâmetro para simular cenários
    memoria_episodica: Annotated[list[dict], operator.add]  # 3 nós escrevem no mesmo passo
    conflito: float
    confianca: float
    precisa_humano: bool
    parecer: str     # justificativa do árbitro (ou "dispensado")
    ticket: str      # preenchido só pelo escalonamento humano
    resposta: str


class SaldoStateSemReducer(TypedDict):
    """Igual, mas SEM reducer: usado só para provar o InvalidUpdateError."""
    projeto: str
    task_id: str
    orcamento_mensagens: float
    memoria_episodica: list[dict]
    conflito: float
    confianca: float
    precisa_humano: bool
    parecer: str
    ticket: str
    resposta: str


def brl(valor: float) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# 3) Especialistas (dados fixos, sem LLM) -> cada um devolve 1 envelope
def agente_mensagens(state: SaldoState) -> dict:
    env = Envelope(sender="AgenteMensagens", recipient="Detector", task_id=state["task_id"],
                   status="done", payload={"orcamento": state["orcamento_mensagens"],
                                           "fonte": "M0004", "confirmado": False})
    return {"memoria_episodica": [env.model_dump()]}


def agente_financeiro(state: SaldoState) -> dict:
    env = Envelope(sender="AgenteFinanceiro", recipient="Detector", task_id=state["task_id"],
                   status="done", payload={**FINANCEIRO, "confirmado": True})
    return {"memoria_episodica": [env.model_dump()]}


def agente_agenda(state: SaldoState) -> dict:
    env = Envelope(sender="AgenteAgenda", recipient="Detector", task_id=state["task_id"],
                   status="done", payload=AGENDA)
    return {"memoria_episodica": [env.model_dump()]}


def _por_remetente(state) -> dict:
    return {e["sender"]: e["payload"] for e in state["memoria_episodica"]}


# 4) Detector (Python puro): conflito relativo entre mensagens e financeiro
def detectar_conflito(state: SaldoState) -> Command[Literal["arbitro", "responder"]]:
    fontes = _por_remetente(state)
    msg, fin = fontes["AgenteMensagens"]["orcamento"], fontes["AgenteFinanceiro"]["orcamento"]
    conflito = round(abs(msg - fin) / fin, 2)
    if conflito > LIMITE_CONFLITO:
        return Command(update={"conflito": conflito}, goto="arbitro")
    return Command(update={"conflito": conflito, "confianca": 1.0, "precisa_humano": False,
                           "parecer": "Fontes alinhadas; arbitragem dispensada."},
                   goto="responder")


# 5) Árbitro (Python, regra ponderada)
def arbitro(state: SaldoState) -> Command[Literal["escalonar_humano", "responder"]]:
    """Dado confirmado no financeiro vence mensagem solta; quanto maior a divergência,
    menor a confiança: confianca = 0,90 - conflito."""
    confianca = round(max(0.0, CONFIANCA_FINANCEIRO - state["conflito"]), 2)
    precisa_humano = confianca < LIMIAR_HUMANO
    parecer = ("Valor escolhido: orçamento do financeiro (confirmado), que pesa mais que a "
               f"menção em mensagem. Confiança {confianca:.2f} = 0,90 - conflito {state['conflito']:.2f}.")
    return Command(update={"confianca": confianca, "precisa_humano": precisa_humano, "parecer": parecer},
                   goto="escalonar_humano" if precisa_humano else "responder")


def escalonar_humano(state: SaldoState) -> dict:
    return {"ticket": f"[TICKET {state['task_id']}] Revisar orçamento do {state['projeto']}: "
                      f"confiança {state['confianca']:.2f} < {LIMIAR_HUMANO}."}


# 6) Resposta final
def responder(state: SaldoState) -> dict:
    f = _por_remetente(state)
    fin, msg, ag = f["AgenteFinanceiro"], f["AgenteMensagens"], f["AgenteAgenda"]
    saldo = fin["orcamento"] - fin["pagamentos_confirmados"]
    texto = (f"Saldo do {state['projeto']}: {brl(saldo)} (orçamento {brl(fin['orcamento'])} do "
             f"financeiro - pagamentos confirmados {brl(fin['pagamentos_confirmados'])}). "
             f"Próxima visita de {ag['tipo']}: {ag['proxima_visita']}.")
    if state["conflito"] > LIMITE_CONFLITO:
        texto += (f" Divergência de {state['conflito']:.0%}: as mensagens ({msg['fonte']}) citam "
                  f"{brl(msg['orcamento'])}, mas o financeiro registra {brl(fin['orcamento'])}. "
                  f"{state['parecer']}")
    if state.get("ticket"):
        texto += f" Encaminhado para revisão humana: {state['ticket']}"
    return {"resposta": texto}


# 7) Grafo: fan-out (3 x START) e fan-in (lista -> detector)
def montar_grafo(estado=SaldoState):
    b = StateGraph(estado)
    for nome, fn in (("agente_mensagens", agente_mensagens), ("agente_financeiro", agente_financeiro),
                     ("agente_agenda", agente_agenda), ("detectar_conflito", detectar_conflito),
                     ("arbitro", arbitro), ("escalonar_humano", escalonar_humano),
                     ("responder", responder)):
        # input_schema explícito: senão o add_node lê a anotação "SaldoState" da função e
        # mistura os dois estados ("Channel 'memoria_episodica' already exists ...").
        b.add_node(nome, fn, input_schema=estado)
    b.add_edge(START, "agente_mensagens")
    b.add_edge(START, "agente_financeiro")
    b.add_edge(START, "agente_agenda")
    b.add_edge(["agente_mensagens", "agente_financeiro", "agente_agenda"], "detectar_conflito")
    b.add_edge("escalonar_humano", "responder")
    b.add_edge("responder", END)
    return b.compile()


def entrada(orcamento_mensagens: float, task_id: str) -> dict:
    return {"projeto": "projeto Alfa", "task_id": task_id, "orcamento_mensagens": orcamento_mensagens,
            "memoria_episodica": [], "conflito": 0.0, "confianca": 0.0, "precisa_humano": False,
            "parecer": "", "ticket": "", "resposta": ""}


def rodar(grafo, titulo, orcamento_mensagens, task_id):
    print(f"\n{'=' * 70}\n{titulo} · mensagens citam {brl(orcamento_mensagens)}")
    passos = []
    for chunk in grafo.stream(entrada(orcamento_mensagens, task_id)):
        passos.extend(chunk)
    estado = grafo.invoke(entrada(orcamento_mensagens, task_id))
    print("Nós executados:", " -> ".join(passos))
    print(f"Envelopes na memória episódica: {len(estado['memoria_episodica'])} "
          f"({[e['sender'] for e in estado['memoria_episodica']]})")
    print(f"Conflito: {estado['conflito']:.2f} | Confiança: {estado['confianca']:.2f} | "
          f"Humano: {estado['precisa_humano']}")
    print("Resposta:", estado["resposta"])
    return passos, estado


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    grafo = montar_grafo()
    if "--mensagens" in sys.argv:  # cenário livre: --mensagens 10500
        valor = float(sys.argv[sys.argv.index("--mensagens") + 1])
        rodar(grafo, "CENÁRIO LIVRE", valor, "T-ALFA-LIVRE")
        return
    print("Grafo (Mermaid):\n" + grafo.get_graph().draw_mermaid())

    p1, e1 = rodar(grafo, "CENÁRIO 1 · alinhado", 10000, "T-ALFA-01")
    p2, e2 = rodar(grafo, "CENÁRIO 2 · divergência moderada", 11500, "T-ALFA-02")
    p3, e3 = rodar(grafo, "CENÁRIO 3 · conflitante", 12000, "T-ALFA-03")

    # Sem reducer: os três especialistas escrevem a mesma chave no mesmo passo
    try:
        montar_grafo(SaldoStateSemReducer).invoke(entrada(10000, "T-SEM-REDUCER"))
        erro_sem_reducer = "nenhum erro"
    except InvalidUpdateError as erro:
        erro_sem_reducer = f"{type(erro).__name__}: {str(erro).splitlines()[0]}"
    print(f"\n{'=' * 70}\nSem reducer -> {erro_sem_reducer}")

    especialistas = {"agente_mensagens", "agente_financeiro", "agente_agenda"}
    verificacoes = [
        ("Fan-out: os 3 especialistas rodam antes do detector, em qualquer ordem",
         all(set(p[:3]) == especialistas and p[3] == "detectar_conflito" for p in (p1, p2, p3))),
        ("Memória episódica com 3 envelopes nos três cenários",
         all(len(e["memoria_episodica"]) == 3 for e in (e1, e2, e3))),
        ("Alinhado: saldo R$ 8.000,00", "R$ 8.000,00" in e1["resposta"]),
        ("Alinhado: árbitro não roda", "arbitro" not in p1),
        ("Moderado (15%): árbitro roda e decide sem humano",
         "arbitro" in p2 and "escalonar_humano" not in p2 and not e2["precisa_humano"]),
        ("Conflitante: árbitro roda", "arbitro" in p3),
        ("Conflitante: resposta cita as duas fontes e os dois valores",
         all(t in e3["resposta"] for t in ("mensagens", "financeiro", "R$ 12.000,00", "R$ 10.000,00"))),
        ("Conflitante: confiança < 0,75 escala para humano",
         e3["precisa_humano"] and "escalonar_humano" in p3 and "TICKET" in e3["resposta"]),
        ("Sem reducer: InvalidUpdateError", erro_sem_reducer.startswith("InvalidUpdateError")),
    ]
    print("\nVerificações:")
    for nome, ok in verificacoes:
        print(f"  [{'OK' if ok else 'FALHOU'}] {nome}")
    sys.exit(0 if all(ok for _, ok in verificacoes) else 1)


if __name__ == "__main__":
    main()
