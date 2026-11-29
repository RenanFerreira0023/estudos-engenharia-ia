"""Desafio 2 · Registrar um pagamento só com aprovação (aula 25/11).

Padrão moderno de human-in-the-loop: interrupt() condicional + Command(resume=...).

    START -> verificar -> aprovar -> registrar -> END
                            |
                            +-- valor > R$ 1.000: interrupt(payload) e espera a pessoa
                            +-- valor <= R$ 1.000: auto_approved, sem pausa

Tudo em Python puro (dados fixos, sem LLM).

Como rodar (a partir da raiz do repositório, com a .venv):
    python "Arquiteturas Multiagentes com LangGraph/aula 25-11/Desafio 2 - Registrar um pagamento so com aprovacao/pagamento_aprovacao.py"
    ... pagamento_aprovacao.py --decisao approved   # pausa com R$ 3.000 e retoma com a decisão que você escolher
"""

import sys
from typing import TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

LIMITE_APROVACAO = 1000.0  # política da equipe: acima disso, só com aprovação humana

# Dados fictícios
MENSAGENS = {
    "M0010": {"autor": "Bruno", "projeto": "projeto Alfa", "texto": "o Alfa pagou a 2ª parcela, R$ 3.000"},
    "M0011": {"autor": "Bruno", "projeto": "projeto Beta", "texto": "o Beta pagou a taxa de vistoria, R$ 500"},
}
PARCELAS_ABERTAS = {
    "projeto Alfa": [{"parcela": 2, "valor": 3000.0}],
    "projeto Beta": [{"parcela": 1, "valor": 500.0}],
}
PAGAMENTOS: dict[str, dict] = {}  # "banco" de pagamentos registrados (chave = thread_id)


class PagamentoState(TypedDict):
    mensagem_id: str
    projeto: str
    valor: float
    verificado: bool
    decisao: str     # auto_approved | approved | rejected | bloqueado
    resultado: str


# 1) verificar: só leitura, como o audit_agent da aula
def verificar(state: PagamentoState) -> dict:
    msg = MENSAGENS.get(state["mensagem_id"])
    em_aberto = [p for p in PARCELAS_ABERTAS.get(state["projeto"], []) if p["valor"] == state["valor"]]
    ok = msg is not None and msg["projeto"] == state["projeto"] and bool(em_aberto)
    return {"verificado": ok}


# 2) aprovar: pausa SÓ quando a regra pede
def aprovar(state: PagamentoState) -> dict:
    if not state["verificado"]:
        return {"decisao": "bloqueado"}  # nada a aprovar: a verificação falhou
    if state["valor"] > LIMITE_APROVACAO:
        decisao = interrupt({
            "pergunta": "Aprovar registro de pagamento acima de R$ 1.000?",
            "mensagem_id": state["mensagem_id"],
            "mensagem": MENSAGENS[state["mensagem_id"]]["texto"],
            "projeto": state["projeto"],
            "valor": state["valor"],
        })
        return {"decisao": decisao}
    return {"decisao": "auto_approved"}


# 3) registrar: grava só se aprovado ou automático
def registrar(state: PagamentoState, config) -> dict:
    if state["decisao"] in ("approved", "auto_approved"):
        PAGAMENTOS[config["configurable"]["thread_id"]] = {
            "mensagem_id": state["mensagem_id"], "projeto": state["projeto"],
            "valor": state["valor"], "decisao": state["decisao"]}
        return {"resultado": f"Pagamento de R$ {state['valor']:.2f} ({state['projeto']}) REGISTRADO ({state['decisao']})."}
    if state["decisao"] == "bloqueado":
        return {"resultado": "Pagamento NÃO registrado: mensagem ou parcela em aberto não conferem."}
    return {"resultado": f"Pagamento de R$ {state['valor']:.2f} ({state['projeto']}) REJEITADO pelo operador."}


def montar_grafo():
    b = StateGraph(PagamentoState)
    b.add_node("verificar", verificar)
    b.add_node("aprovar", aprovar)
    b.add_node("registrar", registrar)
    b.add_edge(START, "verificar")
    b.add_edge("verificar", "aprovar")
    b.add_edge("aprovar", "registrar")
    b.add_edge("registrar", END)
    return b.compile(checkpointer=MemorySaver())


def entrada(mensagem_id, projeto, valor) -> dict:
    return {"mensagem_id": mensagem_id, "projeto": projeto, "valor": valor,
            "verificado": False, "decisao": "", "resultado": ""}


def rodar(grafo, entrada_ou_command, thread_id) -> tuple[list[str], dict | None]:
    """Roda com stream_mode='updates' e devolve os nós percorridos e o payload do interrupt (se houver)."""
    config = {"configurable": {"thread_id": thread_id}}
    caminho, payload = [], None
    for update in grafo.stream(entrada_ou_command, config, stream_mode="updates"):
        for no, valor in update.items():
            caminho.append(no)
            if no == "__interrupt__":
                payload = valor[0].value
    print(f"  [{thread_id}] caminho:", " -> ".join(caminho))
    return caminho, payload


def pausar_e_mostrar(grafo, thread_id):
    caminho, payload = rodar(grafo, entrada("M0010", "projeto Alfa", 3000.0), thread_id)
    print("  payload de __interrupt__:", payload)
    snap = grafo.get_state({"configurable": {"thread_id": thread_id}})
    print("  get_state -> next:", snap.next)
    print("  get_state -> estado salvo:", snap.values)
    print("  PAGAMENTOS antes do resume:", PAGAMENTOS)
    return caminho, payload, snap


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    grafo = montar_grafo()

    if "--decisao" in sys.argv:  # caso livre
        decisao = sys.argv[sys.argv.index("--decisao") + 1]
        pausar_e_mostrar(grafo, "livre")
        rodar(grafo, Command(resume=decisao), "livre")
        print("  resultado:", grafo.get_state({"configurable": {"thread_id": "livre"}}).values["resultado"])
        return

    print("Grafo (Mermaid):\n" + grafo.get_graph().draw_mermaid())

    print("=" * 70 + "\nCASO 1 · R$ 3.000 com Command(resume='approved')")
    c1, payload1, snap1 = pausar_e_mostrar(grafo, "pag-approved")
    vazio_antes_1 = "pag-approved" not in PAGAMENTOS
    c1r, _ = rodar(grafo, Command(resume="approved"), "pag-approved")
    final1 = grafo.get_state({"configurable": {"thread_id": "pag-approved"}}).values
    print("  resultado:", final1["resultado"])

    print("=" * 70 + "\nCASO 2 · R$ 3.000 com Command(resume='rejected') em outra thread")
    c2, payload2, snap2 = pausar_e_mostrar(grafo, "pag-rejected")
    c2r, _ = rodar(grafo, Command(resume="rejected"), "pag-rejected")
    final2 = grafo.get_state({"configurable": {"thread_id": "pag-rejected"}}).values
    print("  resultado:", final2["resultado"])

    print("=" * 70 + "\nCASO 3 · R$ 500 (abaixo do limite)")
    c3, payload3 = rodar(grafo, entrada("M0011", "projeto Beta", 500.0), "pag-500")
    final3 = grafo.get_state({"configurable": {"thread_id": "pag-500"}})
    print("  resultado:", final3.values["resultado"], "| next:", final3.next)

    print("=" * 70 + "\nCASO 4 · mensagem inexistente M9999 (R$ 3.000)")
    c4, payload4 = rodar(grafo, entrada("M9999", "projeto Alfa", 3000.0), "pag-invalido")
    final4 = grafo.get_state({"configurable": {"thread_id": "pag-invalido"}}).values
    print("  resultado:", final4["resultado"])

    print("\nPAGAMENTOS no fim:", PAGAMENTOS)

    verificacoes = [
        ("R$ 3.000: pausa com payload (mensagem, projeto, valor)",
         c1[-1] == "__interrupt__" and payload1 and {"mensagem", "projeto", "valor"} <= payload1.keys()),
        ("R$ 3.000: nada gravado antes do resume", vazio_antes_1 and snap1.values["resultado"] == ""),
        ("R$ 3.000: next aponta para 'aprovar'", snap1.next == ("aprovar",) and snap2.next == ("aprovar",)),
        ("Pausa não perde o estado (verificado=True salvo)",
         snap1.values["verificado"] is True and snap1.values["valor"] == 3000.0),
        ("Retomada roda só aprovar -> registrar (verificar não repete)", c1r == ["aprovar", "registrar"]),
        ("'approved' grava", final1["decisao"] == "approved" and "pag-approved" in PAGAMENTOS),
        ("'rejected' não grava", final2["decisao"] == "rejected" and "pag-rejected" not in PAGAMENTOS),
        ("R$ 500: auto_approved, sem pausa, direto ao fim",
         final3.values["decisao"] == "auto_approved" and "__interrupt__" not in c3 and final3.next == ()
         and "pag-500" in PAGAMENTOS),
        ("Mensagem inexistente: bloqueado sem pausa e sem gravar",
         final4["decisao"] == "bloqueado" and payload4 is None and "pag-invalido" not in PAGAMENTOS),
    ]
    print("\nVerificações:")
    for nome, ok in verificacoes:
        print(f"  [{'OK' if ok else 'FALHOU'}] {nome}")
    sys.exit(0 if all(ok for _, ok in verificacoes) else 1)


if __name__ == "__main__":
    main()
