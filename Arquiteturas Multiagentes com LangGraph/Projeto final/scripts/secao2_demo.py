"""Seção 2 · a equipe em ação (API real, dados fictícios).

  python scripts/secao2_demo.py               # todos os casos
  python scripts/secao2_demo.py --caso pagamento
  python scripts/secao2_demo.py --diagrama    # só o Mermaid do grafo (sem custo)
"""
import argparse
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

from secretaria_lg.base import Contexto, preparar_banco_demo, preparar_financeiro_demo  # noqa: E402
from secretaria_lg.equipe import construir_equipe  # noqa: E402
from secretaria_lg.medicao import Medidor  # noqa: E402

CTX = Contexto("demo", "ana")
PASTA = RAIZ / "execucao" / "secao2"


def visitas(banco):
    with sqlite3.connect(banco) as con:
        return con.execute("SELECT inicio_em, estado FROM propostas_visita").fetchall()


def agentes(s):
    return [d["agente"] for d in s["delegacoes"]]


CASOS = {
    "cadastro": ("O cliente Alfa está cadastrado?", "só registros; cita Alfa",
                 lambda s, r, b: agentes(s) == ["registros"] and "Alfa" in r),
    "visita": ("Agende uma visita presencial ao cliente Alfa em 21/12/2026 das 10h às 11h (horário de Brasília), "
               "no CEP 01310-100, número 1000.", "1 proposta pendente no banco, 21/12 10h (13:00 UTC)",
               lambda s, r, b: len(visitas(b)) == 1 and visitas(b)[0][0].startswith("2026-12-21T13:00")
               and visitas(b)[0][1] == "pendente"),
    "composto": ("Veja nas mensagens para quando ficou remarcada a visita ao Alfa e confira se eu tenho algum "
                 "conflito na agenda nesse horário.", "fontes antes de registros; 11/11 das 10h às 11h",
                 lambda s, r, b: agentes(s)[:2] == ["fontes", "registros"] and "11/11" in r
                 and "consultar_disponibilidade" in s["achados"][1]["ferramentas"]),
    "pagamento": ("Segundo as mensagens, quanto o projeto Alfa já pagou?", "cita R$ 3.000 confirmados e R$ 5.000 relatados",
                  lambda s, r, b: (s["conferencia"] or {}).get("status") == "divergente"
                  and "5.000" in r and "3.000" in r),
}


def rodar(nome, com_conferencia=True):
    pedido, criterio, confere = CASOS[nome]
    pasta = PASTA / f"{nome}-{'com' if com_conferencia else 'sem'}"
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True)
    banco = pasta / "secretaria.sqlite3"
    preparar_financeiro_demo(banco, preparar_banco_demo(banco, com_indice=nome in ("composto", "pagamento")))
    print(f"\n{'=' * 78}\n[{nome}] conferência {'LIGADA' if com_conferencia else 'DESLIGADA'}\nPEDIDO: {pedido}")
    grafo, medidor, t0 = construir_equipe(banco, CTX, com_conferencia=com_conferencia), Medidor(), time.perf_counter()
    s = grafo.invoke({"messages": [HumanMessage(pedido)]}, {"callbacks": [medidor], "recursion_limit": 40})
    tempo = time.perf_counter() - t0
    for i, (d, a) in enumerate(zip(s["delegacoes"], s["achados"]), 1):
        print(f"  {i}. {d['por']} → {d['agente']} | motivo: {d['motivo']}\n     instrução: {d['instrucao']}")
        print(f"     ferramentas: {a['ferramentas']} | fontes: {[f['id'] for f in a['fontes']]}\n     achado: {a['texto'][:300]}")
    if s["conferencia"]:
        print(f"  CONFERÊNCIA [{s['conferencia']['status']}]: {s['conferencia']['nota']}")
    resposta = next(m.content for m in reversed(s["messages"]) if isinstance(m, AIMessage))
    print(f"RESPOSTA: {resposta}")
    ids = {f["id"] for a in s["achados"] for f in a["fontes"]}
    citadas = {int(i) for i in re.findall(r"\bM(\d{4})\b", resposta)}
    ok = bool(confere(s, resposta, banco)) and citadas <= ids if com_conferencia else None
    if ok is not None:
        print(f"CHECAGEM: {'OK' if ok else 'FALHOU'} ({criterio})")
    print(f"CUSTO: {medidor.chamadas_llm} chamadas, {medidor.tokens} tokens, {tempo:.1f}s", flush=True)
    return nome, com_conferencia, ok, medidor.chamadas_llm, medidor.tokens, tempo


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--caso", choices=CASOS)
    ap.add_argument("--diagrama", action="store_true")
    args = ap.parse_args()
    if args.diagrama:
        print(construir_equipe(PASTA / "nao_usado.sqlite3", CTX).get_graph(xray=True).draw_mermaid())
        sys.exit()
    linhas = []
    for nome in [args.caso] if args.caso else CASOS:
        if nome == "pagamento":
            linhas.append(rodar(nome, com_conferencia=False))
        linhas.append(rodar(nome))
    print(f"\n{'=' * 78}\n{'caso':<11}| conferência | ok     | LLM | tokens | tempo")
    for n, c, ok, l, t, s in linhas:
        print(f"{n:<11}| {'ligada' if c else 'desligada':<11} | {'—' if ok is None else 'sim' if ok else 'não':<6} | {l:>3} | {t:>6} | {s:.1f}s")
