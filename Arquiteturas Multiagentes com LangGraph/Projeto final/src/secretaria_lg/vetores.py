"""Índice vetorial do agente Fontes no Supabase (Postgres + pgvector), com o FAISS do bloco 1 como alternativa.

Mesma interface do `IndiceFontes` do bloco 1 (`preparar` e `buscar`), para o especialista não saber onde está o
índice. Três decisões:

1. O Supabase guarda SÓ IDs, versão e vetor. O texto, o autor e a data continuam no SQLite e são lidos de lá depois
   da busca. Se o banco remoto vazar, não sai nenhuma mensagem legível.
2. Toda linha tem `empresa_id` e `corpus_id`, e toda busca filtra pelos dois. Antes de buscar, o acesso ao corpus é
   revalidado no SQLite (`banco._corpus`), como no bloco 1.
3. A tabela fica com RLS ligado e sem políticas: a API REST pública do Supabase (chave anon) não lê nada. Só a
   conexão direta com a senha do banco, que fica no `.env`, enxerga a tabela.

Sem `SUPABASE_DB_URL`, ou com o Supabase fora do ar, a ferramenta usa o FAISS local do bloco 1.
"""

import os
from pathlib import Path

from .base import RAIZ_CURSO, RAIZ_PROJETO

MODELO_EMBEDDINGS = "text-embedding-3-small"
DIMENSOES = 1536
TABELA = "fontes_vetores"

SQL_PREPARAR = [
    "create extension if not exists vector",
    f"""create table if not exists {TABELA}(
        empresa_id text not null,
        corpus_id integer not null,
        mensagem_id integer not null,
        modelo_id text not null,
        versao_corpus text not null,
        embedding vector({DIMENSOES}) not null,
        criado_em timestamptz not null default now(),
        primary key (empresa_id, corpus_id, modelo_id, mensagem_id))""",
    f"alter table {TABELA} enable row level security",
    f"create index if not exists {TABELA}_hnsw on {TABELA} using hnsw (embedding vector_cosine_ops)",
]


def obter_url_supabase(arquivo_env: Path | None = None) -> str | None:
    """Lê SUPABASE_DB_URL do ambiente ou do .env (do projeto ou da raiz do curso). Nunca imprime o valor."""
    url = os.environ.get("SUPABASE_DB_URL")
    if url:
        return url
    from dotenv import dotenv_values
    for arquivo in ([Path(arquivo_env)] if arquivo_env else [RAIZ_PROJETO / ".env", RAIZ_CURSO / ".env"]):
        if arquivo.is_file():
            url = dotenv_values(arquivo, encoding="utf-8").get("SUPABASE_DB_URL")
            if url:
                return url
    return None


def _literal(vetor) -> str:
    """Formato de texto do pgvector: '[0.1,0.2,...]'. Evita depender do pacote python `pgvector`."""
    return "[" + ",".join(f"{float(x):.7g}" for x in vetor) + "]"


class IndicePGVector:
    """Mesma interface do IndiceFontes (FAISS) do bloco 1, com o índice no Supabase."""

    backend = "supabase_pgvector"

    def __init__(self, banco, url: str, conectar=None):
        self.banco = banco
        self.url = url
        self._conectar = conectar  # injeção para testes; o padrão é psycopg.connect

    def _conexao(self):
        if self._conectar:
            return self._conectar()
        import psycopg
        return psycopg.connect(self.url, connect_timeout=15)

    def _mensagens(self, ctx, corpus_id):
        self.banco._corpus(ctx, corpus_id)  # levanta PermissionError se o usuário não pode ler este corpus
        return [dict(linha) for linha in self.banco.con.execute(
            """SELECT id,instante_utc,autor,texto FROM mensagens_importadas
               WHERE empresa_id=? AND corpus_id=? ORDER BY id""", (ctx.empresa_id, corpus_id))]

    def criar_tabela(self):
        with self._conexao() as con:
            for comando in SQL_PREPARAR:
                con.execute(comando)

    def _estado(self, con, ctx, corpus_id, modelo_id):
        linha = con.execute(
            f"""select count(*), min(versao_corpus), max(versao_corpus) from {TABELA}
                where empresa_id=%s and corpus_id=%s and modelo_id=%s""",
            (ctx.empresa_id, corpus_id, modelo_id)).fetchone()
        return linha[0], linha[1] if linha[1] == linha[2] else None

    def preparar(self, ctx, corpus_id, embeddings, modelo_id=MODELO_EMBEDDINGS):
        """Ação explícita: manda os textos ao provedor de embeddings e grava só os vetores no Supabase."""
        from secretaria.indice_fontes import _versao

        mensagens = self._mensagens(ctx, corpus_id)
        if not mensagens:
            raise ValueError("Corpus sem mensagens para indexar.")
        versao = _versao(mensagens)
        self.criar_tabela()
        with self._conexao() as con:
            total, versao_atual = self._estado(con, ctx, corpus_id, modelo_id)
            if total == len(mensagens) and versao_atual == versao:
                return {"estado": "atual", "mensagens": total, "versao_corpus": versao, "backend": self.backend}
        vetores = embeddings.embed_documents([m["texto"] for m in mensagens])
        if len(vetores) != len(mensagens) or any(len(v) != DIMENSOES for v in vetores):
            raise ValueError("Embeddings incompatíveis com as mensagens.")
        with self._conexao() as con, con.transaction():  # apaga e regrava junto: nunca fica meio índice
            con.execute(f"delete from {TABELA} where empresa_id=%s and corpus_id=%s and modelo_id=%s",
                        (ctx.empresa_id, corpus_id, modelo_id))
            con.cursor().executemany(
                f"""insert into {TABELA}(empresa_id,corpus_id,mensagem_id,modelo_id,versao_corpus,embedding)
                    values (%s,%s,%s,%s,%s,%s::vector)""",
                [(ctx.empresa_id, corpus_id, m["id"], modelo_id, versao, _literal(v))
                 for m, v in zip(mensagens, vetores)])
        return {"estado": "preparado", "mensagens": len(mensagens), "versao_corpus": versao, "backend": self.backend}

    def buscar(self, ctx, corpus_id, pergunta, embeddings, modelo_id=MODELO_EMBEDDINGS, limite=3):
        """Revalida o acesso no SQLite, recusa índice desatualizado e devolve o texto lido do SQLite."""
        from secretaria.indice_fontes import _versao

        if type(limite) is not int or not 1 <= limite <= 10:
            raise ValueError("Limite deve estar entre 1 e 10.")
        if not isinstance(pergunta, str) or not pergunta.strip():
            raise ValueError("Informe a pergunta.")
        mensagens = {m["id"]: m for m in self._mensagens(ctx, corpus_id)}
        vetor = _literal(embeddings.embed_query(pergunta))
        with self._conexao() as con:
            total, versao = self._estado(con, ctx, corpus_id, modelo_id)
            if total == 0:
                raise LookupError("Índice não preparado para este corpus.")
            if total != len(mensagens) or versao != _versao(list(mensagens.values())):
                raise ValueError("Índice desatualizado ou de outro corpus; prepare novamente.")
            linhas = con.execute(
                f"""select mensagem_id, 1 - (embedding <=> %s::vector) as similaridade from {TABELA}
                    where empresa_id=%s and corpus_id=%s and modelo_id=%s
                    order by embedding <=> %s::vector limit %s""",
                (vetor, ctx.empresa_id, corpus_id, modelo_id, vetor, limite)).fetchall()
        return [{"corpus_id": corpus_id, "mensagem_id": mid,
                 **{c: mensagens[mid][c] for c in ("instante_utc", "autor", "texto")},
                 "similaridade": round(float(sim), 4)}
                for mid, sim in linhas if mid in mensagens]


def criar_embeddings():
    from langchain_openai import OpenAIEmbeddings
    from .base import obter_chave_api
    return OpenAIEmbeddings(model=MODELO_EMBEDDINGS, api_key=obter_chave_api(), max_retries=0, timeout=30)


def ferramenta_busca_fontes(caminho_banco, ctx, url: str | None = None, embeddings=None, conectar=None):
    """Substitui buscar_mensagens_fonte do bloco 1: tenta o Supabase e, se não der, usa o FAISS local.

    `url=None` lê do .env; `url=""` força o FAISS (modo sem credenciais).
    """
    from langchain_core.tools import tool
    from secretaria.indice_fontes import IndiceFontes, pasta_indice_do_banco, reordenar_fontes_afirmativas

    from .base import Banco

    url = obter_url_supabase() if url is None else url

    @tool
    def buscar_mensagens_fonte(corpus_id: int, pergunta: str) -> dict:
        """Busca os 3 trechos mais parecidos com a pergunta; fornece IDs de fonte, não soma valores."""
        try:
            emb = embeddings or criar_embeddings()
        except ValueError:
            return {"status": "api_nao_configurada"}
        aviso = ""
        try:
            with Banco(caminho_banco) as banco:
                achados, backend = None, ""
                if url:
                    try:
                        achados = IndicePGVector(banco, url, conectar).buscar(ctx, corpus_id, pergunta, emb)
                        backend = IndicePGVector.backend
                    except (PermissionError, ValueError):
                        raise
                    except Exception as erro:  # noqa: BLE001 - Supabase fora do ar ou índice ausente: cai no FAISS
                        aviso = f"Supabase indisponível ({type(erro).__name__}); busca feita no índice local."
                if achados is None:
                    indice = IndiceFontes(banco, pasta_indice_do_banco(banco))
                    arquivo_indice, arquivo_manifesto = indice._arquivos(corpus_id)
                    banco._corpus(ctx, corpus_id)
                    if not arquivo_indice.is_file() or not arquivo_manifesto.is_file():
                        return {"status": "indice_pendente", "aviso": aviso,
                                "mensagem": "Índice de fontes pendente: prepare este corpus antes de buscar fontes."}
                    achados = indice.buscar(ctx, corpus_id, pergunta, emb, MODELO_EMBEDDINGS, limite=3)
                    backend = "faiss_local"
            achados, criterio = reordenar_fontes_afirmativas(pergunta, achados)
            resposta = {"status": "ok", "backend": backend, "criterio_ordenacao": criterio,
                        "fontes": [{**a, "texto": a["texto"][:1200]} for a in achados],
                        "limite": "Busca top-k localiza trechos; não comprova saldo ou soma exaustiva."}
            return {**resposta, "aviso": aviso} if aviso else resposta
        except PermissionError:
            return {"status": "acesso_negado"}
        except ValueError as erro:
            return {"status": "indice_desatualizado_ou_consulta_invalida", "mensagem": str(erro)[:300]}
        except Exception as erro:  # noqa: BLE001 - falha da API de embeddings
            return {"status": "falha_api_embeddings", "tipo": type(erro).__name__}

    return buscar_mensagens_fonte
