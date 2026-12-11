"""Seção 2 sem API: delegação, isolamento do estado privado e verificação cruzada."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402
from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

from secretaria_lg.base import (  # noqa: E402
    CONVERSA_FICTICIA, Banco, Contexto, preparar_banco_demo, preparar_financeiro_demo)
from secretaria_lg.equipe import (  # noqa: E402
    FERRAMENTAS_POR_ESPECIALISTA, SupervisorDecision, conferir_recebimentos, construir_equipe,
    remover_citacoes_sem_fonte)
from secretaria_lg.modelo_falso import (  # noqa: E402
    RoteadorRoteirizado, chamada, ferramentas_offline, roteiro)

PERGUNTA = "Segundo as mensagens, quanto o Alfa já pagou?"


def ir(proximo, instrucao="tarefa"):
    return SupervisorDecision(proximo=proximo, instrucao=instrucao, rationale="roteiro")


class EquipeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.banco = Path(tmp.name) / "secretaria.sqlite3"
        self.corpus = preparar_banco_demo(self.banco)
        preparar_financeiro_demo(self.banco, self.corpus)

    def montar(self, usuario="ana", decisoes=None, resposta="O Alfa pagou R$ 5.000,00. [fixture]", **kw):
        ctx = Contexto("demo", usuario)
        modelos = {
            "fontes": roteiro(chamada("consultar_mensagens_estruturado",
                                      {"corpus_id": self.corpus, "pergunta": "Alfa recebimento"}, "f1"),
                              AIMessage(content="Relatos de R$ 3.000 e R$ 2.000. [fixture]")),
            "registros": roteiro(chamada("buscar_cliente", {"termo": "Alfa"}, "r1"),
                                 AIMessage(content="Alfa Serviços cadastrado. [fixture]")),
            "financeiro": roteiro(chamada("consultar_financeiro_projeto", {"termo": "Alfa"}, "d1"),
                                  AIMessage(content="Consulta feita. [fixture]")),
            "compor": roteiro(AIMessage(content=resposta), AIMessage(content="Segundo turno. [fixture]")),
        }
        return construir_equipe(self.banco, ctx, modelos=modelos, ferramentas=ferramentas_offline(self.banco, ctx),
                                roteador=RoteadorRoteirizado(*(decisoes or [ir("fontes"), ir("FINISH")])), **kw)

    def perguntar(self, grafo, cfg=None, texto=PERGUNTA):
        return grafo.invoke({"messages": [HumanMessage(texto)]}, cfg)

    def test_especialistas_tem_ferramentas_disjuntas_e_completas(self):
        nomes = [f for fs in FERRAMENTAS_POR_ESPECIALISTA.values() for f in fs]
        self.assertEqual(len(nomes), len(set(nomes)))
        self.assertEqual(set(nomes), {f.name for f in ferramentas_offline(self.banco, Contexto("demo", "ana"))})

    def test_conferencia_muda_a_resposta(self):
        sem = self.perguntar(self.montar(com_conferencia=False))
        com = self.perguntar(self.montar())
        self.assertNotIn("3.000", sem["messages"][-1].content)
        self.assertEqual(com["conferencia"]["status"], "divergente")
        self.assertEqual((com["conferencia"]["relatado_centavos"], com["conferencia"]["confirmado_centavos"]),
                         (500_000, 300_000))
        self.assertIn("confirma só R$ 3.000,00", com["messages"][-1].content)
        self.assertEqual([(d["agente"], d["por"]) for d in com["delegacoes"]],
                         [("fontes", "supervisor"), ("coletar_relatos", "conferencia"), ("financeiro", "conferencia")])

    def test_conferencia_busca_relatos_quando_o_supervisor_so_vai_ao_financeiro(self):
        saida = self.perguntar(self.montar(decisoes=[ir("financeiro"), ir("FINISH")], resposta="R$ 3.000,00."))
        self.assertEqual([(d["agente"], d["por"]) for d in saida["delegacoes"]],
                         [("financeiro", "supervisor"), ("coletar_relatos", "conferencia")])
        self.assertEqual(saida["conferencia"]["status"], "divergente")
        self.assertIn("5.000", saida["messages"][-1].content)

    def test_citacao_sem_fonte_sai_da_resposta(self):
        self.assertEqual(remover_citacoes_sem_fonte("Pagou R$ 3.000,00. (M0004)", set()), "Pagou R$ 3.000,00.")
        self.assertEqual(remover_citacoes_sem_fonte("Remarcada (ID: M0013).", {13}), "Remarcada (ID: M0013).")
        self.assertEqual(remover_citacoes_sem_fonte("Dito (M0009, M0004).", {9}), "Dito (M0009).")

    def test_corpus_de_outro_usuario_nao_gera_fonte(self):
        saida = self.perguntar(self.montar("carla", resposta="Sem acesso. [fixture]"))
        self.assertEqual(saida["achados"][0]["fontes"], [])
        self.assertIsNone(saida["conferencia"])

    def test_atendente_nao_recebe_valor_do_financeiro(self):
        carla = Contexto("demo", "carla")                      # corpus próprio: lê a conversa, não o financeiro
        with Banco(self.banco) as banco:
            self.corpus = banco.selecionar_corpus(carla, "Conversa da Carla")
            banco.importar(carla, self.corpus, CONVERSA_FICTICIA)
        saida = self.perguntar(self.montar("carla"))
        self.assertEqual(saida["conferencia"]["status"], "sem_acesso")
        self.assertNotIn("confirmado_centavos", saida["conferencia"])
        self.assertNotIn("3.000", saida["messages"][-1].content)

    def test_conversa_interna_fica_privada_e_mural_zera_por_turno(self):
        grafo = self.montar(decisoes=[ir("registros"), ir("FINISH"), ir("FINISH")], checkpointer=MemorySaver())
        cfg = {"configurable": {"thread_id": "ana:t"}}
        um = self.perguntar(grafo, cfg, "O cliente Alfa está cadastrado?")
        self.assertEqual([m.type for m in um["messages"]], ["human", "ai"])     # sem ToolMessage no estado do pai
        self.assertEqual(um["achados"][0]["ferramentas"], ["buscar_cliente"])
        dois = self.perguntar(grafo, cfg, "Obrigada!")
        self.assertEqual(len(dois["messages"]), 4)
        self.assertEqual((dois["achados"], dois["delegacoes"]), ([], []))

    def test_limite_de_delegacoes(self):
        ctx = Contexto("demo", "ana")
        fala = [AIMessage(content="nada") for _ in range(9)]
        grafo = construir_equipe(self.banco, ctx, ferramentas=ferramentas_offline(self.banco, ctx),
                                 modelos={n: roteiro(*fala) for n in ("fontes", "registros", "financeiro", "compor")},
                                 roteador=RoteadorRoteirizado(*[ir("registros"), ir("fontes")] * 4))
        saida = self.perguntar(grafo, {"recursion_limit": 40}, "O cliente Alfa está cadastrado?")
        self.assertEqual(len(saida["delegacoes"]), 5)

    def test_nao_repete_especialista_sem_achado_novo(self):
        saida = self.perguntar(self.montar(decisoes=[ir("registros"), ir("registros")]),
                               texto="O cliente Alfa está cadastrado?")
        self.assertEqual([d["agente"] for d in saida["delegacoes"]], ["registros"])

    def test_conferencia_so_age_em_pergunta_de_pagamento(self):
        achado = {"agente": "fontes", "instrucao": "", "texto": "", "ferramentas": [], "dados": {},
                  "fontes": [{"id": 9, "autor": "Bruno", "texto": "Recebimento de R$ 3.000,00 do Alfa"}]}
        self.assertIsNone(conferir_recebimentos("Quem falou do Alfa?", [achado]))
        self.assertIsNone(conferir_recebimentos("Qual o saldo do Alfa?", []))             # só banco: nada a cruzar
        self.assertEqual(conferir_recebimentos("Quanto foi pago?", [achado])["falta"], "coletar_relatos")
        self.assertEqual(conferir_recebimentos("Quanto foi pago?", [achado], ("coletar_relatos",))["falta"], "financeiro")
        self.assertEqual(conferir_recebimentos("Quanto foi pago?", [achado], ("coletar_relatos", "financeiro"))["status"], "sem_registro")


if __name__ == "__main__":
    unittest.main()
