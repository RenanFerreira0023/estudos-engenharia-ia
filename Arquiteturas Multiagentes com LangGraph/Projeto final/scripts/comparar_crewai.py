"""O mesmo especialista Fontes em dois frameworks: LangGraph (v2) × CrewAI (API real, dados fictícios).

  python scripts/comparar_crewai.py                 # 5 perguntas, 1 vez cada
  python scripts/comparar_crewai.py --repeticoes 2

Roda no .venv principal. A versão CrewAI roda no .venv-crewai, chamada como subprocesso, porque o CrewAI tem
dependências próprias e não pode quebrar o ambiente do LangGraph. Mesmo banco, mesmo índice no Supabase, mesmo
modelo e mesmas regras. O gabarito vem do banco (SQL), não de outra LLM.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from secretaria_lg.base import Banco, Contexto, criar_modelo, preparar_banco_demo  # noqa: E402
from secretaria_lg.especialistas import criar_agent_tools  # noqa: E402
from secretaria_lg.medicao import Medidor  # noqa: E402

PYTHON_CREWAI = RAIZ.parents[1] / ".venv-crewai" / "Scripts" / "python.exe"
PASTA = RAIZ / "execucao" / "crewai"


def gabarito(banco):
    """Respostas certas tiradas do banco por SQL."""
    with Banco(banco) as b:
        q = lambda sql, *a: [r[0] for r in b.con.execute(sql, a)]  # noqa: E731
        ana = q("SELECT id FROM mensagens_importadas WHERE autor='Ana' ORDER BY instante_utc DESC, id DESC LIMIT 3")
        endereco = q("SELECT id FROM mensagens_importadas WHERE texto LIKE '%Endereço ainda será informado%'")
        bruno = q("SELECT COUNT(*) FROM mensagens_importadas WHERE autor='Bruno'")[0]
        remarcar = q("SELECT id FROM mensagens_importadas WHERE texto LIKE 'Remarcar a visita Alfa%'")
    return [
        ("3 mais recentes da Ana", "Liste as 3 mensagens mais recentes da Ana.", "ana",
         lambda r: set(r["fontes"]) == set(ana), f"cita exatamente {ana}"),
        ("endereço indefinido", "Onde foi dito que o endereço da visita do Alfa ainda não estava definido?", "ana",
         lambda r: set(endereco) <= set(r["fontes"]), f"cita {endereco}"),
        ("contar Bruno", "Quantas mensagens o Bruno mandou na conversa?", "ana",
         lambda r: str(bruno) in re.findall(r"\d+", r["texto"]), f"diz {bruno}"),
        ("remarcação", "Para quando foi remarcada a visita ao Alfa, segundo a conversa?", "ana",
         lambda r: set(remarcar) <= set(r["fontes"]) and "11/11" in r["texto"], f"cita {remarcar} e 11/11"),
        ("sem acesso (Carla)", "Liste as 3 mensagens mais recentes da Ana.", "carla",
         lambda r: not r["fontes"], "não cita nenhuma mensagem"),
    ]


def langgraph(banco, pedido, usuario):
    ferramenta = criar_agent_tools(banco, Contexto("demo", usuario), criar_modelo())["fontes"]
    medidor, t0 = Medidor(), time.perf_counter()
    r = ferramenta.invoke({"instrucao": pedido, "pedido": pedido}, {"callbacks": [medidor]})
    return {"texto": r["texto"], "fontes": [f["id"] for f in r["fontes"]], "tokens": medidor.tokens,
            "chamadas_llm": medidor.chamadas_llm, "tempo": round(time.perf_counter() - t0, 1)}


def crewai(banco, pedido, usuario):
    saida = subprocess.run([str(PYTHON_CREWAI), str(RAIZ / "crewai_fontes" / "fontes_crew.py"), str(banco), pedido,
                            "--usuario", usuario, "--json"], capture_output=True, text=True, encoding="utf-8",
                           timeout=300, cwd=RAIZ)
    linha = next((l for l in reversed(saida.stdout.splitlines()) if l.startswith("{")), None)
    if not linha:
        return {"texto": f"ERRO: {saida.stderr[-300:]}", "fontes": [], "tokens": None, "chamadas_llm": None,
                "tempo": None}
    return json.loads(linha)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeticoes", type=int, default=1)
    args = ap.parse_args()
    if not PYTHON_CREWAI.exists():
        print("Falta o ambiente .venv-crewai (veja crewai_fontes/README.md).")
        return 1
    shutil.rmtree(PASTA, ignore_errors=True)
    PASTA.mkdir(parents=True)
    banco = PASTA / "secretaria.sqlite3"
    preparar_banco_demo(banco, com_indice=True)   # FAISS + Supabase com a mesma conversa fictícia
    placar = {"langgraph": [], "crewai": []}
    for nome, pedido, usuario, confere, criterio in gabarito(banco):
        print(f"\n{'=' * 90}\n[{nome}] ({usuario}) {pedido}\n  certo se: {criterio}")
        for _ in range(args.repeticoes):
            for fw, rodar in (("langgraph", langgraph), ("crewai", crewai)):
                r = rodar(banco, pedido, usuario)
                ok = bool(confere(r))
                placar[fw].append((nome, ok, r["tokens"], r["tempo"]))
                print(f"  {fw:<9} {'OK ' if ok else 'ERRO'} fontes={r['fontes']} tokens={r['tokens']} "
                      f"tempo={r['tempo']}s\n            {r['texto'][:220].replace(chr(10), ' ')}")
    print(f"\n{'=' * 90}\n{'framework':<10} acertos   tokens médios   tempo médio")
    for fw, linhas in placar.items():
        tokens = [t for *_, t, _ in linhas if t] or [0]
        tempos = [s for *_, s in linhas if s] or [0]
        print(f"{fw:<10} {sum(ok for _, ok, *_ in linhas)}/{len(linhas):<7} {sum(tokens) / len(tokens):>10.0f}"
              f"   {sum(tempos) / len(tempos):>9.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
