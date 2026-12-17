"""Supabase + pgvector no agente Fontes (API real de embeddings, dados fictícios).

  python scripts/supabase_fontes.py

1. Prepara o banco de demonstração e indexa a conversa fictícia no Supabase (e no FAISS local).
2. Faz as mesmas perguntas nos dois índices e compara os IDs devolvidos.
3. Mostra o que ficou guardado no Supabase: só IDs e vetores, nenhum texto.
4. Carla, sem acesso à conversa, pede a mesma busca: acesso negado, antes de tocar no Supabase.
5. Com uma URL quebrada, a ferramenta cai no FAISS e avisa.
6. Uma pergunta aberta passa pelo grafo inteiro, e o Fontes busca no Supabase.
"""
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from secretaria_lg.base import Banco, Contexto, preparar_banco_demo  # noqa: E402
from secretaria_lg.vetores import (  # noqa: E402
    MODELO_EMBEDDINGS, TABELA, IndicePGVector, criar_embeddings, ferramenta_busca_fontes, obter_url_supabase)

PASTA = RAIZ / "execucao" / "supabase"
ANA, CARLA = Contexto("demo", "ana"), Contexto("demo", "carla")
PERGUNTAS = [
    "Quando o cliente Alfa aceitou o orçamento?",
    "Alguém falou de pagamento recebido?",
    "Qual foi o endereço combinado para a visita?",
]
PERGUNTA_GRAFO = "Na conversa, onde foi dito que o endereço da visita do Alfa ainda não estava definido?"


def main():
    url = obter_url_supabase()
    if not url:
        print("SUPABASE_DB_URL não está no .env: rode sem Supabase (a Fontes usa o FAISS local).")
        return 1
    shutil.rmtree(PASTA, ignore_errors=True)
    PASTA.mkdir(parents=True)
    banco = PASTA / "secretaria.sqlite3"
    corpus = preparar_banco_demo(banco, com_indice=True)
    emb = criar_embeddings()

    from secretaria.indice_fontes import IndiceFontes, pasta_indice_do_banco
    with Banco(banco) as b:
        pg = IndicePGVector(b, url)
        print("1) Preparo no Supabase:", {k: v for k, v in pg.preparar(ANA, corpus, emb).items() if k != "versao_corpus"})
        faiss = IndiceFontes(b, pasta_indice_do_banco(b))
        print("\n2) Mesma pergunta nos dois índices (top 3):")
        iguais = 0
        for pergunta in PERGUNTAS:
            a = pg.buscar(ANA, corpus, pergunta, emb)
            f = faiss.buscar(ANA, corpus, pergunta, emb, MODELO_EMBEDDINGS, limite=3)
            ids_a, ids_f = [x["mensagem_id"] for x in a], [x["mensagem_id"] for x in f]
            iguais += ids_a == ids_f
            print(f"   - {pergunta}\n     Supabase {ids_a} {[x['similaridade'] for x in a]}\n     FAISS    {ids_f}"
                  f"\n     1º trecho: {a[0]['autor']}: {a[0]['texto'][:90]}")
        print(f"   Mesma ordem nos dois: {iguais}/{len(PERGUNTAS)}")

        with pg._conexao() as con:
            colunas = [r[0] for r in con.execute(
                "select column_name from information_schema.columns where table_name=%s order by ordinal_position",
                (TABELA,))]
            total = con.execute(f"select count(*) from {TABELA} where empresa_id=%s", (ANA.empresa_id,)).fetchone()[0]
            rls = con.execute("select relrowsecurity from pg_class where relname=%s", (TABELA,)).fetchone()[0]
        print(f"\n3) Tabela {TABELA} no Supabase: {total} linhas da empresa demo; colunas {colunas}")
        print(f"   Tem coluna de texto? {'texto' in colunas}  |  RLS ligado (API pública bloqueada)? {rls}")

    print("\n4) Carla pede a mesma busca:")
    print("  ", ferramenta_busca_fontes(banco, CARLA).invoke({"corpus_id": corpus, "pergunta": PERGUNTAS[0]}))

    print("\n5) Supabase fora do ar (URL quebrada de propósito):")
    quebrada = ferramenta_busca_fontes(banco, ANA, url="postgresql://x:y@host-que-nao-existe.invalid:5432/postgres")
    r = quebrada.invoke({"corpus_id": corpus, "pergunta": PERGUNTAS[0]})
    print(f"   status={r['status']} backend={r.get('backend')} aviso={r.get('aviso')}")
    print(f"   IDs: {[x['mensagem_id'] for x in r.get('fontes', [])]}")

    print(f"\n6) Grafo completo, pergunta aberta: {PERGUNTA_GRAFO}")
    from secretaria_lg.agente_react import config_thread
    from secretaria_lg.secretaria import construir_secretaria, entrada_do_usuario
    from langgraph.checkpoint.memory import MemorySaver
    grafo = construir_secretaria(banco, ANA, checkpointer=MemorySaver())
    estado = grafo.invoke(entrada_do_usuario(PERGUNTA_GRAFO),
                          {**config_thread("ana", "supabase"), "recursion_limit": 50, "run_name": "v2-supabase",
                           "tags": ["v2", "supabase"]})
    for achado in estado["achados"]:
        backends = sorted({b for b in ("supabase_pgvector", "faiss_local")
                           if any(b in e for e in achado.get("evidencias", []))})
        print(f"   [{achado['agente']}] ferramentas={achado.get('ferramentas')} índice usado={backends or '-'}")
    print("   RESPOSTA:", estado["resposta"]["texto"][:400])
    return 0


if __name__ == "__main__":
    sys.exit(main())
