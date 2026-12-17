"""Busca da Fontes sem internet: alternativa FAISS, Supabase fora do ar e permissão (embeddings falsos)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from langchain_core.embeddings import DeterministicFakeEmbedding  # noqa: E402

from secretaria_lg.base import Banco, Contexto, preparar_banco_demo  # noqa: E402
from secretaria_lg.vetores import (  # noqa: E402
    DIMENSOES, MODELO_EMBEDDINGS, IndicePGVector, _literal, ferramenta_busca_fontes)

ANA, CARLA = Contexto("demo", "ana"), Contexto("demo", "carla")


def supabase_fora():
    raise ConnectionError("sem rede")


class VetoresTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.banco = Path(tmp.name) / "secretaria.sqlite3"
        self.corpus = preparar_banco_demo(self.banco)
        self.emb = DeterministicFakeEmbedding(size=DIMENSOES)
        from secretaria.indice_fontes import IndiceFontes, pasta_indice_do_banco
        with Banco(self.banco) as b:
            IndiceFontes(b, pasta_indice_do_banco(b)).preparar(ANA, self.corpus, self.emb, MODELO_EMBEDDINGS)
        self.args = {"corpus_id": self.corpus, "pergunta": "pagamento do Alfa"}

    def test_sem_url_usa_faiss_local(self):
        r = ferramenta_busca_fontes(self.banco, ANA, url="", embeddings=self.emb).invoke(self.args)
        self.assertEqual((r["status"], r["backend"]), ("ok", "faiss_local"))
        self.assertEqual(len(r["fontes"]), 3)
        self.assertNotIn("aviso", r)

    def test_supabase_fora_cai_no_faiss_e_avisa(self):
        busca = ferramenta_busca_fontes(self.banco, ANA, url="postgresql://falsa", embeddings=self.emb,
                                        conectar=supabase_fora)
        r = busca.invoke(self.args)
        self.assertEqual((r["status"], r["backend"]), ("ok", "faiss_local"))
        self.assertIn("Supabase indisponível", r["aviso"])

    def test_sem_acesso_ao_corpus_nem_chega_no_supabase(self):
        chamadas = []
        busca = ferramenta_busca_fontes(self.banco, CARLA, url="postgresql://falsa", embeddings=self.emb,
                                        conectar=lambda: chamadas.append(1) or supabase_fora())
        self.assertEqual(busca.invoke(self.args), {"status": "acesso_negado"})
        self.assertEqual(chamadas, [])

    def test_preparar_recusa_embedding_de_tamanho_errado(self):
        with Banco(self.banco) as b:
            pg = IndicePGVector(b, "postgresql://falsa", conectar=ContextoFalso)
            with self.assertRaises(ValueError):
                pg.preparar(ANA, self.corpus, DeterministicFakeEmbedding(size=8))

    def test_formato_do_vetor(self):
        self.assertEqual(_literal([0.5, -1, 2e-8]), "[0.5,-1,2e-08]")


class ContextoFalso:
    """Conexão que aceita tudo e diz que o índice está vazio (para chegar na checagem de tamanho)."""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a, **k):
        return self

    def fetchone(self):
        return (0, None, None)


if __name__ == "__main__":
    unittest.main()
