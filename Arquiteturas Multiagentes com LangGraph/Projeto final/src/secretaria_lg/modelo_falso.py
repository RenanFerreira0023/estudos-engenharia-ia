"""Modo sem chave de API: um chat model roteirizado que aceita bind_tools.

Serve para os testes e para o professor rodar o grafo sem custo. As respostas são
roteiros fixos (identificados como fixture), nunca apresentadas como saída real da API.
"""

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage


class ModeloRoteirizado(GenericFakeChatModel):
    """Devolve as AIMessages da lista, em ordem. bind_tools não muda nada."""

    def bind_tools(self, tools, **kwargs):  # noqa: ARG002
        return self

    def with_structured_output(self, schema, **kwargs):  # noqa: ARG002
        raise NotImplementedError("Use RoteiroEstruturado para saídas estruturadas.")


def roteiro(*mensagens: AIMessage) -> ModeloRoteirizado:
    return ModeloRoteirizado(messages=iter(mensagens))


def chamada(nome: str, args: dict, id_: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": nome, "args": args, "id": id_, "type": "tool_call"}])


class RoteadorRoteirizado:
    """Supervisor sem API: devolve as decisões da lista, em ordem."""

    def __init__(self, *decisoes):
        self._decisoes = iter(decisoes)

    def invoke(self, mensagens):  # noqa: ARG002
        return next(self._decisoes)


def ferramentas_offline(caminho_banco, ctx) -> list:
    """As 11 ferramentas do bloco 1, com a busca em mensagens trocada por busca de palavras no SQLite.

    As duas originais (índice vetorial e plano por LLM) precisam de chave de API.
    """
    from langchain_core.tools import tool

    from .base import Banco, criar_ferramentas_agenda

    def procurar(corpus_id: int, pergunta: str, limite: int) -> list[dict] | None:
        """None = corpus de outro usuário (o bloco 1 só deixa o importador ler)."""
        palavras = [p.lower() for p in pergunta.split() if len(p) > 3]
        with Banco(caminho_banco) as banco:
            try:
                banco._corpus(ctx, corpus_id)      # mesma checagem de acesso do bloco 1
            except PermissionError:
                return None
            linhas = [dict(r) for r in banco.con.execute(
                "SELECT id, autor, texto FROM mensagens_importadas WHERE empresa_id=? AND corpus_id=? ORDER BY id",
                (ctx.empresa_id, corpus_id))]
        achadas = [m for m in linhas if all(p in m["texto"].lower() for p in palavras)]
        return achadas[:limite]

    @tool
    def buscar_mensagens_fonte(corpus_id: int, pergunta: str) -> dict:
        """Busca por palavras (modo sem chave)."""
        achadas = procurar(corpus_id, pergunta, 3)
        if achadas is None:
            return {"status": "acesso_negado"}
        return {"status": "ok", "fontes": [{"mensagem_id": m["id"], "autor": m["autor"], "texto": m["texto"]}
                                           for m in achadas]}

    @tool
    def consultar_mensagens_estruturado(corpus_id: int, pergunta: str) -> dict:
        """Lista por palavras (modo sem chave)."""
        achadas = procurar(corpus_id, pergunta, 50)
        return {"status": "acesso_negado"} if achadas is None else {"status": "ok", "mensagens": achadas}

    trocas = {f.name: f for f in (buscar_mensagens_fonte, consultar_mensagens_estruturado)}
    return [trocas.get(f.name, f) for f in criar_ferramentas_agenda(caminho_banco, ctx)]
