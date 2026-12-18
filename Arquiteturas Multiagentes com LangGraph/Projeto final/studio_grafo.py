"""Ponto de entrada do LangGraph Studio (`langgraph dev`, ver langgraph.json).

O servidor do LangGraph cuida de threads, runs e checkpoints, então o grafo é compilado SEM checkpointer próprio.
Na primeira carga, prepara um banco de demonstração fictício (o mesmo dos cenários) e cria um grafo por usuário:
  - secretaria_ana   (administrador: vê tudo)
  - secretaria_carla (atendente: o financeiro fica bloqueado)

Na pausa de aprovação, retome no Studio com um destes valores (JSON):
  {"acao": "aprovar"}
  {"acao": "rejeitar"}
  {"acao": "editar", "inicio": "2027-01-15T15:00:00-03:00", "fim": "2027-01-15T16:00:00-03:00"}
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ / "src"))

from secretaria_lg.base import Contexto, preparar_banco_demo, preparar_financeiro_demo  # noqa: E402
from secretaria_lg.secretaria import construir_secretaria  # noqa: E402

BANCO = RAIZ / "execucao" / "studio" / "secretaria.sqlite3"
if not BANCO.exists():
    BANCO.parent.mkdir(parents=True, exist_ok=True)
    preparar_financeiro_demo(BANCO, preparar_banco_demo(BANCO, com_indice=True))

secretaria_ana = construir_secretaria(BANCO, Contexto("demo", "ana"))
secretaria_carla = construir_secretaria(BANCO, Contexto("demo", "carla"))
