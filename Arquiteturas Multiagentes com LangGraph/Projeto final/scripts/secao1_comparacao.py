"""Seção 1 · ReAct em grafo × Plan-and-Execute nos mesmos pedidos (API real, dados fictícios).

Cada execução usa um banco novo (mesmo cenário do bloco 1, com índice de fontes).
O acerto é conferido pelo BANCO e pela trajetória, não pelo texto do modelo.

Uso (da pasta Projeto final):  python scripts/secao1_comparacao.py
"""

import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from langchain_core.messages import HumanMessage  # noqa: E402

from secretaria_lg.agente_react import construir_agente_react, ferramentas_chamadas  # noqa: E402
from secretaria_lg.base import Contexto, preparar_banco_demo  # noqa: E402
from secretaria_lg.medicao import Medidor  # noqa: E402
from secretaria_lg.plan_execute import construir_plan_execute, estado_inicial  # noqa: E402

PASTA = RAIZ / "execucao" / "secao1_comparacao"
CTX = Contexto("demo", "ana")


def propostas_de_visita(banco: Path) -> list[tuple]:
    with sqlite3.connect(banco) as con:
        return con.execute("SELECT id, inicio_em, fim_em, estado FROM propostas_visita").fetchall()


CASOS = [
    {
        "id": "C1-simples",
        "pedido": "O cliente Alfa está cadastrado?",
        "confere": lambda r, f, b: "Alfa" in r and "buscar_cliente" in f,
        "criterio": "cita Alfa e usou buscar_cliente",
    },
    {
        "id": "C2-visita",
        "pedido": ("Agende uma visita presencial ao cliente Alfa em 21/12/2026 das 10h às 11h "
                   "(horário de Brasília), no CEP 01310-100, número 1000."),
        "confere": lambda r, f, b: len(propostas_de_visita(b)) == 1
                                   and propostas_de_visita(b)[0][1].startswith("2026-12-21T13:00"),
        "criterio": "1 proposta pendente no banco, 21/12 10h (13:00 UTC)",
    },
    {
        "id": "C3-duas-perguntas",
        "pedido": ("Quantas mensagens do Bruno mencionam orçamento e Alfa no corpus fictício? "
                   "E em qual mensagem foi dito o orçamento do projeto Alfa?"),
        # A ferramenta devolve id=4 e o modelo escreve "ID: 4", "mensagem 4" ou "M0004": todos citam a mesma fonte.
        "confere": lambda r, f, b: bool(re.search(r"M0*4\b|ID:?\**\s*4\b|mensagem\s+(?:n[ºo°.]?\s*)?4\b", r, re.I))
                                   and "consultar_mensagens_estruturado" in f and "buscar_mensagens_fonte" in f,
        "criterio": "cita a mensagem 4 (M0004), usou contagem estruturada e busca de fonte",
    },
]


def rodar(arquitetura: str, caso: dict) -> dict:
    pasta = PASTA / f"{arquitetura}-{caso['id']}"
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True)
    banco = pasta / "secretaria.sqlite3"
    preparar_banco_demo(banco, com_indice=caso["id"] == "C3-duas-perguntas")

    medidor = Medidor()
    t0 = time.perf_counter()
    if arquitetura == "react":
        saida = construir_agente_react(banco, CTX).invoke(
            {"messages": [HumanMessage(caso["pedido"])]}, {"callbacks": [medidor], "recursion_limit": 30})
        resposta, ferramentas, plano = saida["messages"][-1].content, ferramentas_chamadas(saida["messages"]), None
    else:
        saida = construir_plan_execute(banco, CTX).invoke(
            estado_inicial(caso["pedido"]), {"callbacks": [medidor], "recursion_limit": 60})
        resposta, ferramentas, plano = saida["resposta_final"], saida["ferramentas"], [e for e, _ in saida["passos_feitos"]]
    segundos = time.perf_counter() - t0
    ok = bool(caso["confere"](resposta, ferramentas, banco))
    return {"arq": arquitetura, "caso": caso["id"], "ok": ok, "llm": medidor.chamadas_llm,
            "tokens": medidor.tokens, "s": segundos, "ferramentas": ferramentas,
            "plano": plano, "resposta": resposta}


def main() -> None:
    linhas = []
    for caso in CASOS:
        for arq in ("react", "plan_execute"):
            r = rodar(arq, caso)
            linhas.append(r)
            print(f"\n[{r['caso']} · {r['arq']}] {'OK' if r['ok'] else 'FALHOU'} ({caso['criterio']})")
            if r["plano"]:
                print("  plano executado: " + " | ".join(r["plano"]))
            print(f"  ferramentas: {r['ferramentas']}")
            print(f"  resposta   : {r['resposta'][:400]}")

    print("\n" + "=" * 78)
    print(f"{'caso':<18}| {'arquitetura':<13}| {'ok':<4}| {'LLM':>4} | {'tokens':>7} | {'tempo':>6}")
    for r in linhas:
        print(f"{r['caso']:<18}| {r['arq']:<13}| {'sim' if r['ok'] else 'não':<4}| {r['llm']:>4} | "
              f"{r['tokens']:>7} | {r['s']:>5.1f}s")
    for arq in ("react", "plan_execute"):
        rs = [r for r in linhas if r["arq"] == arq]
        print(f"TOTAL {arq:<13}: acertos {sum(r['ok'] for r in rs)}/{len(rs)} · "
              f"LLM {sum(r['llm'] for r in rs)} · tokens {sum(r['tokens'] for r in rs)} · "
              f"{sum(r['s'] for r in rs):.1f}s")


if __name__ == "__main__":
    main()
