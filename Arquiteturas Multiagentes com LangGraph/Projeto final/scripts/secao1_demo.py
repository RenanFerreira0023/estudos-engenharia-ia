"""Seção 1 com a API real: ReAct em grafo × create_agent do bloco 1, e conversa retomada
em OUTRO processo pelo checkpointer SQLite.

Uso (da pasta Projeto final, com a .venv da raiz do repositório):
    python scripts/secao1_demo.py            # roda tudo: prepara, processo 1, processo 2
    python scripts/secao1_demo.py --etapa 1  # só o turno 1
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from langchain_core.messages import HumanMessage  # noqa: E402

from secretaria_lg.agente_react import (  # noqa: E402
    abrir_checkpointer, config_thread, construir_agente_react, ferramentas_chamadas,
)
from secretaria_lg.base import Banco, Contexto, criar_agente_agenda, preparar_banco_demo  # noqa: E402

PASTA = RAIZ / "execucao" / "secao1"
BANCO = PASTA / "secretaria.sqlite3"
CHECKPOINTS = PASTA / "checkpoints.sqlite3"
CTX = Contexto("demo", "ana")
CFG = config_thread("ana", "demo-secao1")


def turno(texto: str) -> None:
    cp = abrir_checkpointer(CHECKPOINTS)
    grafo = construir_agente_react(BANCO, CTX, checkpointer=cp)
    antes = len(grafo.get_state(CFG).values.get("messages", []))
    t0 = time.perf_counter()
    saida = grafo.invoke({"messages": [HumanMessage(texto)]}, CFG)
    novas = saida["messages"][antes:]
    print(f"  PID {os.getpid()} · thread {CFG['configurable']['thread_id']}")
    print(f"  mensagens no checkpoint antes do turno: {antes}")
    print(f"  usuário    : {texto}")
    print(f"  ferramentas: {ferramentas_chamadas(novas) or 'nenhuma'}")
    print(f"  resposta   : {saida['messages'][-1].content}")
    print(f"  tempo      : {time.perf_counter() - t0:.1f} s")
    cp.conn.close()


def comparar_com_bloco1(texto: str) -> None:
    with Banco(BANCO) as banco:
        agente = criar_agente_agenda(banco, CTX)
        t0 = time.perf_counter()
        saida = agente.invoke({"messages": [HumanMessage(texto)]})
    print(f"  [bloco 1 · create_agent] ferramentas: {ferramentas_chamadas(saida['messages']) or 'nenhuma'}")
    print(f"  [bloco 1 · create_agent] resposta   : {saida['messages'][-1].content}")
    print(f"  [bloco 1 · create_agent] tempo      : {time.perf_counter() - t0:.1f} s")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--etapa", choices=["tudo", "1", "2"], default="tudo")
    etapa = parser.parse_args().etapa

    if etapa == "tudo":
        shutil.rmtree(PASTA, ignore_errors=True)
        PASTA.mkdir(parents=True)
        preparar_banco_demo(BANCO)
        print("=" * 70 + "\nPROCESSO 1 · grafo ReAct (e o mesmo pedido no create_agent do bloco 1)\n" + "=" * 70,
              flush=True)
        subprocess.run([sys.executable, __file__, "--etapa", "1"], check=True)
        print("\n" + "=" * 70 + "\nPROCESSO 2 · outro processo, mesma thread: a conversa continua\n" + "=" * 70,
              flush=True)
        subprocess.run([sys.executable, __file__, "--etapa", "2"], check=True)
    elif etapa == "1":
        texto = "O cliente Alfa está cadastrado?"
        turno(texto)
        print()
        comparar_com_bloco1(texto)
    else:
        turno("Qual cliente eu mencionei nesta conversa?")


if __name__ == "__main__":
    main()
