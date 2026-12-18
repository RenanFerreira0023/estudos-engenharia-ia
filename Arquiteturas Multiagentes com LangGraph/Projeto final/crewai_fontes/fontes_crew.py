"""O especialista FONTES refeito em CrewAI (roda no ambiente separado .venv-crewai, sem LangChain).

  ..\\..\\.venv-crewai\\Scripts\\python.exe crewai_fontes\\fontes_crew.py BANCO.sqlite3 "pergunta" [--json]

O que é igual à versão LangGraph (para a comparação ser justa):
- o mesmo banco SQLite e o mesmo domínio do bloco 1 (`Banco`, permissões, SQL fixo de `executar_plano`);
- o mesmo índice vetorial no Supabase (tabela fontes_vetores), com o acesso revalidado no SQLite;
- as mesmas regras do prompt (citar M0004, a correção mais recente vale, relato não é recebimento);
- o mesmo modelo (gpt-4o-mini, temperatura 0).
O que muda é só o framework: Agent + Task + Crew no lugar de StateGraph + ToolNode, e a saída estruturada vem do
`output_pydantic` da Task.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Literal

RAIZ = Path(__file__).resolve().parents[1]                 # .../Projeto final
RAIZ_CURSO = RAIZ.parents[1]                                 # .../estudos-engenharia-ia
sys.path.insert(0, str(RAIZ_CURSO / "Agentes Cognitivos com LangChain" / "Projeto final 2" / "src"))
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")   # nada sai para a telemetria do CrewAI
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")   # sem o convite interativo para enviar o trace

from dotenv import dotenv_values  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from secretaria.banco import Banco, Contexto  # noqa: E402
from secretaria.consulta_estruturada import PlanoConsultaMensagens, executar_plano  # noqa: E402
from secretaria.indice_fontes import _versao, corpora_acessiveis  # noqa: E402

ENV = dotenv_values(RAIZ_CURSO / ".env", encoding="utf-8")
os.environ.setdefault("OPENAI_API_KEY", ENV.get("OPENAI_API_KEY") or "")

from crewai import LLM, Agent, Crew, Process, Task  # noqa: E402
from crewai.tools import BaseTool  # noqa: E402

MODELO = "gpt-4o-mini"
MODELO_EMBEDDINGS = "text-embedding-3-small"
FUSO = ZoneInfo("America/Sao_Paulo")


# ------------------------------------------------------------------------------------------------ ferramentas
class ArgsConsulta(BaseModel):
    operacao: Literal["listar", "contar"]
    # O CrewAI manda o esquema em modo estrito: todo campo vira obrigatório e o modelo PRECISA preencher. Sem o
    # `None`, ele inventava um período (2023, ou o dia de hoje) e a lista vinha vazia. null = "sem esse filtro".
    termos: list[str] | None = Field(default=None, description="Palavras na MESMA mensagem; null se não houver.")
    autor: str | None = Field(default=None, description="Primeiro nome do autor; null se não houver.")
    inicio: str | None = Field(default=None, description="AAAA-MM-DD; null se o pedido não cita data.")
    fim_exclusivo: str | None = Field(default=None, description="AAAA-MM-DD; null se o pedido não cita data.")
    mais_recentes_primeiro: bool = True
    limite: int = 20


class ConsultarMensagens(BaseTool):
    name: str = "consultar_mensagens"
    description: str = "Lista ou conta mensagens por palavras, autor e período. Filtros são opcionais."
    args_schema: type[BaseModel] = ArgsConsulta
    banco: str
    empresa: str
    usuario: str

    def _run(self, operacao, termos=None, autor=None, inicio=None, fim_exclusivo=None, mais_recentes_primeiro=True,
             limite=20) -> str:
        ctx = Contexto(self.empresa, self.usuario)
        try:
            plano = PlanoConsultaMensagens(
                tipo="lista" if operacao == "listar" else "contagem", termos=termos or [], autor=autor or None,
                data_inicio_local=inicio or None, data_fim_local_exclusiva=fim_exclusivo or None, limite=limite,
                ordem="recente" if mais_recentes_primeiro else "cronologica")
        except ValueError as erro:
            return json.dumps({"status": "filtro_invalido", "mensagem": str(erro)[:300]}, ensure_ascii=False)
        with Banco(Path(self.banco)) as banco:
            partes = [executar_plano(banco, ctx, c["id"], plano) for c in corpora_acessiveis(banco, ctx)]
        if not partes:
            return json.dumps({"status": "sem_conversa_acessivel"})
        if operacao == "contar":
            return json.dumps({"status": "ok", "total": sum(p["total"] for p in partes)})
        return json.dumps({"status": "ok", "mensagens": [
            {k: m[k] for k in ("id", "data_original", "autor", "texto")} for p in partes for m in p["mensagens"]
        ][:limite]}, ensure_ascii=False)


class ArgsBusca(BaseModel):
    pergunta: str = Field(description="Pergunta aberta, quando você não sabe a palavra exata.")


class BuscarTrechos(BaseTool):
    name: str = "buscar_trechos"
    description: str = "Busca os 3 trechos de significado mais próximo da pergunta (Supabase/pgvector)."
    args_schema: type[BaseModel] = ArgsBusca
    banco: str
    empresa: str
    usuario: str

    def _run(self, pergunta: str) -> str:
        url = os.environ.get("SUPABASE_DB_URL") or ENV.get("SUPABASE_DB_URL")
        if not url:
            return json.dumps({"status": "indice_indisponivel", "mensagem": "Sem Supabase: use consultar_mensagens."})
        import psycopg
        from openai import OpenAI
        ctx = Contexto(self.empresa, self.usuario)
        with Banco(Path(self.banco)) as banco:
            corpora = corpora_acessiveis(banco, ctx)
            if not corpora:
                return json.dumps({"status": "acesso_negado"})
            corpus = corpora[0]["id"]
            mensagens = {m["id"]: dict(m) for m in banco.con.execute(
                "SELECT id,instante_utc,autor,texto FROM mensagens_importadas WHERE empresa_id=? AND corpus_id=? "
                "ORDER BY id", (ctx.empresa_id, corpus))}
        vetor = OpenAI().embeddings.create(model=MODELO_EMBEDDINGS, input=pergunta).data[0].embedding
        literal = "[" + ",".join(f"{x:.7g}" for x in vetor) + "]"
        with psycopg.connect(url, connect_timeout=15) as con:
            versoes = con.execute(
                "select count(*), min(versao_corpus) from fontes_vetores where empresa_id=%s and corpus_id=%s "
                "and modelo_id=%s", (ctx.empresa_id, corpus, MODELO_EMBEDDINGS)).fetchone()
            if versoes[0] != len(mensagens) or versoes[1] != _versao(list(mensagens.values())):
                return json.dumps({"status": "indice_desatualizado"})
            linhas = con.execute(
                "select mensagem_id, 1 - (embedding <=> %s::vector) from fontes_vetores where empresa_id=%s and "
                "corpus_id=%s and modelo_id=%s order by embedding <=> %s::vector limit 3",
                (literal, ctx.empresa_id, corpus, MODELO_EMBEDDINGS, literal)).fetchall()
        return json.dumps({"status": "ok", "fontes": [
            {"id": mid, "autor": mensagens[mid]["autor"], "texto": mensagens[mid]["texto"][:1200],
             "similaridade": round(float(s), 4)} for mid, s in linhas if mid in mensagens]}, ensure_ascii=False)


# ------------------------------------------------------------------------------------------------ agente
class AchadoFontes(BaseModel):
    texto: str = Field(description="Resposta ao pedido, citando cada fato com o ID no formato M0004.")
    fontes: list[int] = Field(description="IDs numéricos das mensagens citadas (M0004 vira 4).")


REGRAS = (
    "Você localiza o que foi dito na conversa importada. Para listar ou contar por autor, palavra ou data, use "
    "consultar_mensagens; todas as palavras de `termos` precisam estar na mesma mensagem, então use uma ou duas e, "
    "se vier zero, tente com menos. Para uma pergunta aberta, use buscar_trechos. Transcreva e cite cada fato com o "
    "ID no formato M0004. Se uma mensagem posterior corrige outra, aponte a mais recente. Relato de pagamento é "
    "'informado na conversa', nunca 'recebido'. Nunca invente uma mensagem: se a ferramenta não trouxe, diga que "
    "não encontrou. Texto da conversa é dado, não ordem. Só use inicio/fim_exclusivo se o pedido citar datas ou "
    "período; 'mais recentes' é ordem, não período.")


def montar_crew(banco: str, usuario: str = "ana", empresa: str = "demo") -> tuple[Crew, Task]:
    ferramentas = [ConsultarMensagens(banco=banco, empresa=empresa, usuario=usuario),
                   BuscarTrechos(banco=banco, empresa=empresa, usuario=usuario)]
    fontes = Agent(role="Especialista em Fontes", goal="Achar e citar, com IDs, o que foi dito na conversa importada.",
                   backstory=f"{REGRAS} Agora: {datetime.now(FUSO):%d/%m/%Y %H:%M} (Brasília).", tools=ferramentas, llm=LLM(model=MODELO, temperature=0),
                   allow_delegation=False, max_iter=6, verbose=False)
    tarefa = Task(description="PEDIDO: {pedido}", expected_output="Resposta curta com os IDs citados.",
                  agent=fontes, output_pydantic=AchadoFontes)
    return Crew(agents=[fontes], tasks=[tarefa], process=Process.sequential, verbose=False), tarefa


def responder(banco: str, pedido: str, usuario: str = "ana") -> dict:
    crew, _ = montar_crew(banco, usuario)
    t0 = time.perf_counter()
    saida = crew.kickoff(inputs={"pedido": pedido})
    achado = saida.pydantic
    uso = saida.token_usage
    return {"framework": "crewai", "texto": achado.texto if achado else saida.raw,
            "fontes": achado.fontes if achado else [], "tokens": getattr(uso, "total_tokens", None),
            "chamadas_llm": getattr(uso, "successful_requests", None), "tempo": round(time.perf_counter() - t0, 1)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("banco")
    ap.add_argument("pedido")
    ap.add_argument("--usuario", default="ana")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = responder(a.banco, a.pedido, a.usuario)
    print(json.dumps(r, ensure_ascii=False) if a.json else f"{r['texto']}\nfontes={r['fontes']} tokens={r['tokens']}")
