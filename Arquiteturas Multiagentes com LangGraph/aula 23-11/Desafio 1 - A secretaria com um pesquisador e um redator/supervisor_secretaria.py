"""Desafio 1 · A secretária com um pesquisador e um redator (aula 23/11).

Supervisor com dois especialistas e os dois tipos de acoplamento:
  - pesquisador: subgrafo DIRETO (ReAct; compartilha `messages` com o pai)
  - redator:     subgrafo com estado PRIVADO, chamado por um WRAPPER
                 (gerar_rascunho -> validar_citacao -> fim; só entrega se citar um ID)

    START -> supervisor --(pesquisador | redator | FINISH)--> ...
             pesquisador -> supervisor      redator -> supervisor      FINISH -> END

Como rodar (a partir da raiz do repositório, com a .venv):
    python "Arquiteturas Multiagentes com LangGraph/aula 23-11/Desafio 1 - A secretaria com um pesquisador e um redator/supervisor_secretaria.py"          # simulado
    python "Arquiteturas Multiagentes com LangGraph/aula 23-11/Desafio 1 - A secretaria com um pesquisador e um redator/supervisor_secretaria.py" --real   # gpt-4o-mini

Modo simulado: supervisor, pesquisador e redator seguem roteiros fixos. Confere ligações,
estados e a validação; NÃO demonstra decisões nem redação reais de uma LLM.
"""

import operator
import re
import sys
import unicodedata
from typing import Annotated, Literal, TypedDict
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolCall
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import BaseModel, Field

PERGUNTA = "O que foi combinado sobre o projeto Alfa? Me dê um resumo de 3 linhas citando as mensagens."

# 1) Mensagens fictícias (ID -> "autor: texto")
MENSAGENS = {
    "M0003": "Carla: projeto Beta aguarda aprovação do cliente",
    "M0004": "Ana: orçamento do Alfa fechado em R$ 10.000",
    "M0005": "Bruno: no Alfa, pagamento em 2 parcelas de R$ 5.000",
    "M0007": "Bruno: visita ao Alfa dia 20/11 às 10h",
    "M0008": "Carla: Beta adiado para dezembro",
    "M0009": "Ana: cliente do Alfa pediu relatório semanal às sextas",
}
PADRAO_ID = re.compile(r"M\d{4}")


def _sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


# 2) Pesquisador: ferramenta + subgrafo ReAct com estado só de messages
@tool
def buscar_mensagens(termo: str) -> str:
    """Busca nas mensagens internas da empresa as que contêm o termo e devolve cada uma
    com seu ID, no formato '[M0004] autor: texto'.

    Args:
        termo: palavra-chave curta, ex: 'alfa'.
    """
    achadas = [f"[{mid}] {txt}" for mid, txt in MENSAGENS.items()
               if _sem_acento(termo) in _sem_acento(txt)]
    return "\n".join(achadas) if achadas else f"Nenhuma mensagem encontrada para '{termo}'."


class PesquisadorState(TypedDict):
    """Mesma chave do pai: é o que permite o acoplamento direto."""
    messages: Annotated[list[BaseMessage], add_messages]


PROMPT_PESQUISADOR = (
    "Você é o Pesquisador. Use buscar_mensagens e devolva SOMENTE os trechos encontrados, "
    "cada um com seu ID entre colchetes (ex.: [M0004] ...). NUNCA escreva resumo, "
    "conclusão ou texto para o cliente: isso é trabalho do Redator."
)


# 3) Redator: estado privado (sem messages) + validação em Python puro
class RedatorState(TypedDict):
    pedido: str
    rascunho: str
    cita_fonte: bool


def validar_citacao(state: RedatorState) -> dict:
    """Sem LLM: o rascunho precisa citar ao menos um ID que EXISTE no dicionário."""
    ids = set(PADRAO_ID.findall(state["rascunho"]))
    return {"cita_fonte": bool(ids & MENSAGENS.keys())}


PROMPT_REDATOR = (
    "Escreva um resumo de exatamente 3 linhas, em português, respondendo ao pedido do "
    "usuário. Use só os trechos fornecidos e cite o ID de cada informação entre colchetes "
    "(ex.: [M0004]). Não invente informações.\n\n"
)


def montar_redator(gerador):
    def gerar_rascunho(state: RedatorState) -> dict:
        return {"rascunho": gerador.invoke(PROMPT_REDATOR + state["pedido"]).content.strip()}

    b = StateGraph(RedatorState)
    b.add_node("gerar_rascunho", gerar_rascunho)
    b.add_node("validar_citacao", validar_citacao)
    b.add_edge(START, "gerar_rascunho")
    b.add_edge("gerar_rascunho", "validar_citacao")
    b.add_edge("validar_citacao", END)
    return b.compile()


# 4) Supervisor
class SupervisorState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    next_worker: str
    decisoes: Annotated[list[str], operator.add]  # log das decisões, para conferir a ordem


class SupervisorDecision(BaseModel):
    """Decisão estruturada de roteamento do Supervisor."""
    next_worker: Literal["pesquisador", "redator", "FINISH"] = Field(
        description="'pesquisador' para buscar trechos com ID nas mensagens; 'redator' para "
                    "escrever o resumo citando os IDs; 'FINISH' quando o resumo validado já foi entregue."
    )
    rationale: str = Field(description="Justificativa breve da decisão.")


PROMPT_SUPERVISOR = (
    "Você é o Supervisor da secretária. Especialistas: 'pesquisador' (busca mensagens e "
    "traz trechos com ID; não redige) e 'redator' (escreve o resumo final citando IDs). "
    "O resumo só vale se vier do redator. Quando o redator entregar um resumo com "
    "citação VALIDA, responda FINISH."
)


# 5) Versões simuladas (sem API)
class SupervisorSimulado:
    def invoke(self, messages) -> SupervisorDecision:
        pesquisou = any(m.type == "tool" for m in messages)
        redigiu = any(getattr(m, "name", None) == "redator" for m in messages)
        if not pesquisou:
            return SupervisorDecision(next_worker="pesquisador", rationale="Falta buscar as mensagens do Alfa.")
        if not redigiu:
            return SupervisorDecision(next_worker="redator", rationale="Trechos com ID obtidos; falta o resumo.")
        return SupervisorDecision(next_worker="FINISH", rationale="Resumo validado entregue.")


class PesquisadorSimulado:
    def invoke(self, messages):
        if messages[-1].type == "tool":
            return AIMessage(content=messages[-1].content)
        return AIMessage(content="", tool_calls=[
            ToolCall(name="buscar_mensagens", args={"termo": "alfa"}, id=uuid4().hex)])


class RedatorSimulado:
    """Monta 3 linhas a partir dos trechos '[Mxxxx] autor: texto' do pedido."""

    def invoke(self, prompt: str):
        trechos = re.findall(r"\[(M\d{4})\] [^:]+: (.+)", prompt)[:3]
        return AIMessage(content="\n".join(f"- {txt} [{mid}]." for mid, txt in trechos))


class RedatorSemCitacao:
    """Para o teste negativo: escreve um resumo sem nenhum ID."""

    def invoke(self, prompt: str):
        return AIMessage(content="O Alfa tem orçamento fechado, pagamento parcelado e visita marcada.")


def criar_modelos(real: bool):
    """Devolve (supervisor_router, pesquisador_llm, redator_llm)."""
    if not real:
        return SupervisorSimulado(), PesquisadorSimulado(), RedatorSimulado()
    from dotenv import load_dotenv
    from langchain_openai import ChatOpenAI

    load_dotenv()
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    return llm.with_structured_output(SupervisorDecision), llm.bind_tools([buscar_mensagens]), llm


# 6) Montagem
def montar_pesquisador(pesquisador_llm):
    def model_node(state: PesquisadorState) -> dict:
        res = pesquisador_llm.invoke([SystemMessage(PROMPT_PESQUISADOR)] + state["messages"])
        res.name = "pesquisador"
        return {"messages": [res]}

    b = StateGraph(PesquisadorState)
    b.add_node("model", model_node)
    b.add_node("tools", ToolNode([buscar_mensagens]))
    b.add_edge(START, "model")
    b.add_conditional_edges("model", tools_condition)
    b.add_edge("tools", "model")
    return b.compile()


def criar_wrapper_redator(redator_subgraph, log_privado=None):
    def redator_wrapper(state: SupervisorState) -> dict:
        """Traduz SupervisorState -> RedatorState e devolve UMA AIMessage ao pai."""
        pedido = "Pedido e trechos:\n" + "\n".join(
            f"{m.type}: {m.content}" for m in state["messages"]
            if isinstance(m.content, str) and m.content)
        sub = redator_subgraph.invoke({"pedido": pedido, "rascunho": "", "cita_fonte": False})
        if log_privado is not None:
            log_privado.append(sub)  # só para o teste conferir o que ficou de fora do pai
        if sub["cita_fonte"]:
            texto = f"[Redator - citação VALIDA]\n{sub['rascunho']}"
        else:
            texto = "[Redator - citação INVALIDA] Resumo não entregue: o rascunho não citou nenhum ID existente."
        return {"messages": [AIMessage(content=texto, name="redator")]}
    return redator_wrapper


def montar_supervisor(supervisor_router, pesquisador_subgraph, redator_wrapper):
    def supervisor_node(state: SupervisorState) -> dict:
        decisao: SupervisorDecision = supervisor_router.invoke(
            [SystemMessage(PROMPT_SUPERVISOR)] + state["messages"]
            + [SystemMessage("Quem deve atuar agora? Escolha: pesquisador, redator ou FINISH.")])
        print(f"[Supervisor] Próximo -> {decisao.next_worker} | Motivo: {decisao.rationale}")
        return {"next_worker": decisao.next_worker, "decisoes": [decisao.next_worker]}

    b = StateGraph(SupervisorState)
    b.add_node("supervisor", supervisor_node)
    b.add_node("pesquisador", pesquisador_subgraph)  # DIRETO: recebe o subgrafo
    b.add_node("redator", redator_wrapper)           # WRAPPER: recebe a função
    b.add_edge(START, "supervisor")
    b.add_conditional_edges("supervisor", lambda s: s["next_worker"],
                            {"pesquisador": "pesquisador", "redator": "redator", "FINISH": END})
    b.add_edge("pesquisador", "supervisor")
    b.add_edge("redator", "supervisor")
    return b.compile()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    real = "--real" in sys.argv
    print("Modo:", "REAL (gpt-4o-mini)" if real else "SIMULADO (roteiros fixos; não é decisão de LLM)")
    supervisor_router, pesquisador_llm, redator_llm = criar_modelos(real)

    pesquisador = montar_pesquisador(pesquisador_llm)
    redator = montar_redator(redator_llm)
    log_privado = []
    grafo = montar_supervisor(supervisor_router, pesquisador, criar_wrapper_redator(redator, log_privado))

    print("\nGrafo pai com get_graph(xray=True) (Mermaid):")
    print(grafo.get_graph(xray=True).draw_mermaid())
    # Observado: o xray também abre o redator, porque o LangGraph detecta o subgrafo
    # usado dentro da função wrapper. O estado dele continua privado mesmo assim.

    # Teste 1: pesquisador sozinho
    print("=== Teste 1 · pesquisador sozinho ===")
    sozinho = pesquisador.invoke({"messages": [HumanMessage(PERGUNTA)]})
    resp_pesq = sozinho["messages"][-1].content
    print(resp_pesq)

    # Teste 2: validação em Python puro
    casos = {"sem ID": "Alfa fechado.", "ID inexistente": "Alfa fechado [M9999].",
             "ID existente": "Alfa fechado [M0004]."}
    validacao = {nome: validar_citacao({"pedido": "", "rascunho": txt, "cita_fonte": False})["cita_fonte"]
                 for nome, txt in casos.items()}
    print("\n=== Teste 2 · validar_citacao ===", validacao)

    # Teste 3: wrapper com redator que não cita -> não entrega o resumo
    wrapper_ruim = criar_wrapper_redator(montar_redator(RedatorSemCitacao()))
    msg_ruim = wrapper_ruim({"messages": [HumanMessage(PERGUNTA)], "next_worker": "", "decisoes": []})
    print("\n=== Teste 3 · wrapper com rascunho sem ID ===\n" + msg_ruim["messages"][0].content)

    # Execução completa
    print("\n=== Execução do supervisor ===")
    final = grafo.invoke({"messages": [HumanMessage(PERGUNTA)], "next_worker": "", "decisoes": []},
                         config={"recursion_limit": 25})
    msgs_redator = [m for m in final["messages"] if getattr(m, "name", None) == "redator"]
    resumo = msgs_redator[-1].content if msgs_redator else ""
    print("\n=== Resposta final (última mensagem do redator) ===\n" + resumo)
    print("\nHistórico do pai:")
    for m in final["messages"]:
        conteudo = m.content if m.content else f"tool_calls={[tc['name'] for tc in m.tool_calls]}"
        print(f"  {m.type:<5} {getattr(m, 'name', '') or '':<12} {conteudo[:80]!r}")

    linhas_resumo = [l for l in resumo.splitlines()[1:] if l.strip()]
    pedido_interno = log_privado[-1]["pedido"] if log_privado else "<nenhum>"
    verificacoes = [
        ("Pesquisador sozinho traz trechos com ID existente",
         bool(set(PADRAO_ID.findall(resp_pesq)) & MENSAGENS.keys())),
        ("validar_citacao: sem ID=False, ID inexistente=False, existente=True",
         validacao == {"sem ID": False, "ID inexistente": False, "ID existente": True}),
        ("Wrapper não entrega resumo sem citação", "INVALIDA" in msg_ruim["messages"][0].content),
        (f"Decisões na ordem pesquisador -> redator -> FINISH ({final['decisoes']})",
         final["decisoes"] == ["pesquisador", "redator", "FINISH"]),
        ("Pai não tem as chaves privadas (pedido, rascunho, cita_fonte)",
         not {"pedido", "rascunho", "cita_fonte"} & set(final)),
        ("Pai recebeu UMA mensagem do redator e não o pedido interno",
         len(msgs_redator) == 1 and all(m.content != pedido_interno for m in final["messages"])),
        ("Resumo final cita ID existente", bool(set(PADRAO_ID.findall(resumo)) & MENSAGENS.keys())),
        (f"Resumo tem até 3 linhas ({len(linhas_resumo)})", 0 < len(linhas_resumo) <= 3),
    ]
    print("\nVerificações:")
    for nome, ok in verificacoes:
        print(f"  [{'OK' if ok else 'FALHOU'}] {nome}")
    if not real:
        print("\nLimite: supervisor, pesquisador e redator SIMULADOS; testam ligações, estados e"
              " validação, não decisões nem redação reais de uma LLM.")
    sys.exit(0 if all(ok for _, ok in verificacoes) else 1)


if __name__ == "__main__":
    main()
