"""Seção 1 sem API: ReAct em grafo, persistência SQLite entre execuções e trimming."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402
from langchain_core.messages.utils import count_tokens_approximately  # noqa: E402

from secretaria_lg.agente_react import (  # noqa: E402
    abrir_checkpointer, config_thread, construir_agente_react, ferramentas_chamadas, recortar_historico,
)
from secretaria_lg.base import Contexto, preparar_banco_demo  # noqa: E402
from secretaria_lg.modelo_falso import chamada, roteiro  # noqa: E402


class ReactEmGrafoTest(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.banco = Path(self.pasta.name) / "secretaria.sqlite3"
        preparar_banco_demo(self.banco)
        self.ctx = Contexto("demo", "ana")

    def tearDown(self):
        self.pasta.cleanup()

    def test_ciclo_agente_tools_agente_com_ferramenta_real_do_bloco1(self):
        modelo = roteiro(chamada("buscar_cliente", {"termo": "Alfa"}, "c1"),
                         AIMessage(content="Sim, Alfa Serviços está cadastrado. [fixture]"))
        grafo = construir_agente_react(self.banco, self.ctx, modelo=modelo)
        saida = grafo.invoke({"messages": [HumanMessage("O cliente Alfa está cadastrado?")]})
        tool_msg = next(m for m in saida["messages"] if isinstance(m, ToolMessage))
        self.assertIn("Alfa Serviços", tool_msg.content)          # a ferramenta do bloco 1 consultou o SQLite
        self.assertEqual(ferramentas_chamadas(saida["messages"]), ["buscar_cliente"])
        self.assertEqual(set(grafo.get_graph().nodes), {"__start__", "agente", "tools", "__end__"})

    def test_conversa_retomada_depois_de_fechar_o_checkpointer(self):
        arquivo = Path(self.pasta.name) / "checkpoints.sqlite3"
        cfg = config_thread("ana", "sessao-1")

        cp1 = abrir_checkpointer(arquivo)                          # "execução 1"
        g1 = construir_agente_react(self.banco, self.ctx, checkpointer=cp1,
                                    modelo=roteiro(AIMessage(content="Anotado: cliente Alfa. [fixture]")))
        g1.invoke({"messages": [HumanMessage("Vou falar do cliente Alfa.")]}, cfg)
        cp1.conn.close()

        cp2 = abrir_checkpointer(arquivo)                          # "execução 2", conexão nova
        g2 = construir_agente_react(self.banco, self.ctx, checkpointer=cp2,
                                    modelo=roteiro(AIMessage(content="Você mencionou o Alfa. [fixture]")))
        antes = g2.get_state(cfg).values["messages"]
        self.assertEqual([m.content for m in antes][0], "Vou falar do cliente Alfa.")
        g2.invoke({"messages": [HumanMessage("Qual cliente mencionei?")]}, cfg)
        self.assertEqual(len(g2.get_state(cfg).values["messages"]), 4)
        self.assertEqual(g2.get_state(config_thread("bruno", "sessao-1")).values, {})  # outra thread, vazia
        cp2.conn.close()


class TrimmingTest(unittest.TestCase):
    def test_janela_cabe_no_limite_e_nao_comeca_em_tool_message(self):
        historico = []
        for i in range(30):
            historico += [HumanMessage(f"Pergunta {i} " + "detalhe " * 40),
                          chamada("buscar_cliente", {"termo": f"C{i}"}, f"id{i}"),
                          ToolMessage(content="resultado " * 60, tool_call_id=f"id{i}"),
                          AIMessage(content=f"Resposta {i} " + "texto " * 30)]
        historico.append(HumanMessage("Pergunta final"))
        janela = recortar_historico(historico, max_tokens=1500)
        self.assertGreater(count_tokens_approximately(historico), 9000)
        self.assertLessEqual(count_tokens_approximately(janela), 1500)
        self.assertIsInstance(janela[0], HumanMessage)
        self.assertEqual(janela[-1].content, "Pergunta final")
        pedidos = {tc["id"] for m in janela for tc in (getattr(m, "tool_calls", None) or [])}
        respostas = {m.tool_call_id for m in janela if isinstance(m, ToolMessage)}
        self.assertTrue(respostas <= pedidos)                        # nenhuma ToolMessage órfã


if __name__ == "__main__":
    unittest.main()
