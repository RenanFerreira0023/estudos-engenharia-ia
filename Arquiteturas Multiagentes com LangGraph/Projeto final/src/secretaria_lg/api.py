"""API da Secretária com LangServe (FastAPI). Rodar com:  python scripts/servidor_api.py

Rotas (cada uma tem /invoke, /batch, /stream e /playground, criadas pelo LangServe):
  POST /secretaria/perguntar/invoke   {"input": {"usuario": "ana", "sessao": "s1", "pedido": "..."}}
  POST /secretaria/decidir/invoke     {"input": {"usuario": "ana", "sessao": "s1", "acao": "aprovar"}}
  GET  /saude

As duas rotas passam pelo `Atendimento`, a mesma porta do terminal e dos testes: fila por thread (double-texting),
aprovação humana com interrupt/resume e checkpoint em SQLite (a conversa sobrevive a reinício do servidor).

LIMITE DE DEMONSTRAÇÃO: o usuário vem no corpo do pedido e só são aceitos os usuários fictícios da empresa demo.
Em produção ele viria de um token validado (OAuth/JWT), nunca do corpo: quem chama poderia se passar por outro.
"""

from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel, Field

from .agente_react import abrir_checkpointer, config_thread
from .atendimento import Atendimento
from .base import Contexto, preparar_banco_demo, preparar_financeiro_demo
from .secretaria import construir_secretaria

EMPRESA = "demo"
USUARIOS_DEMO = ("ana", "bruno", "carla")


class Pergunta(BaseModel):
    usuario: Literal[USUARIOS_DEMO] = Field(description="Usuário fictício da empresa demo.")
    sessao: str = Field(default="principal", max_length=40, description="Conversa (thread) do usuário.")
    pedido: str = Field(min_length=1, max_length=2000)


class Decisao(BaseModel):
    usuario: Literal[USUARIOS_DEMO]
    sessao: str = Field(default="principal", max_length=40)
    acao: Literal["aprovar", "editar", "rejeitar"]
    inicio: str | None = Field(default=None, description="Só para editar: novo início ISO com fuso -03:00.")
    fim: str | None = Field(default=None, description="Só para editar: novo fim ISO com fuso -03:00.")


class Saida(BaseModel):
    situacao: Literal["respondido", "aguardando_decisao"]
    progresso: list[str] = []
    resposta: dict | None = None
    aprovacao: dict | None = None


def _juntar(eventos) -> dict:
    saida = {"situacao": "respondido", "progresso": [], "resposta": None, "aprovacao": None}
    for e in eventos:
        if "progresso" in e:
            saida["progresso"].append(e["progresso"])
        elif "aprovacao" in e:
            saida.update(situacao="aguardando_decisao", aprovacao=e["aprovacao"])
        elif "resposta" in e:
            saida["resposta"] = e["resposta"]
    return saida


def criar_app(pasta: Path, construir=construir_secretaria, preparar: bool = True) -> FastAPI:
    """`construir` existe para os testes trocarem o grafo real por um com modelos falsos."""
    from langserve import add_routes

    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    banco = pasta / "secretaria.sqlite3"
    if preparar and not banco.exists():
        preparar_financeiro_demo(banco, preparar_banco_demo(banco, com_indice=True))
    checkpointer = abrir_checkpointer(pasta / "checkpoints.sqlite3")
    atendimentos: dict[str, Atendimento] = {}  # um grafo por usuário: o ctx (permissões) vai dentro das ferramentas

    def atendimento(usuario: str) -> Atendimento:
        if usuario not in atendimentos:
            atendimentos[usuario] = Atendimento(construir(banco, Contexto(EMPRESA, usuario), checkpointer=checkpointer))
        return atendimentos[usuario]

    def cfg(usuario: str, sessao: str) -> dict:
        return {**config_thread(usuario, sessao), "recursion_limit": 50, "run_name": "api-secretaria",
                "tags": ["api", usuario]}

    def perguntar(p: Pergunta) -> dict:
        p = Pergunta.model_validate(p)
        return _juntar(atendimento(p.usuario).perguntar(p.pedido, cfg(p.usuario, p.sessao)))

    def decidir(d: Decisao) -> dict:
        d = Decisao.model_validate(d)
        campos = {k: v for k, v in {"inicio": d.inicio, "fim": d.fim}.items() if v}
        return _juntar(atendimento(d.usuario).decidir(cfg(d.usuario, d.sessao), d.acao, **campos))

    app = FastAPI(title="Secretária IA (multiagente, LangGraph)", version="2.0",
                  description="Dados fictícios. Nada é gravado sem a decisão humana em /secretaria/decidir.")
    add_routes(app, RunnableLambda(perguntar).with_types(input_type=Pergunta, output_type=Saida),
               path="/secretaria/perguntar")
    add_routes(app, RunnableLambda(decidir).with_types(input_type=Decisao, output_type=Saida),
               path="/secretaria/decidir")

    @app.get("/saude")
    def saude() -> dict:
        return {"status": "ok", "usuarios": list(USUARIOS_DEMO), "grafos_carregados": sorted(atendimentos)}

    return app
