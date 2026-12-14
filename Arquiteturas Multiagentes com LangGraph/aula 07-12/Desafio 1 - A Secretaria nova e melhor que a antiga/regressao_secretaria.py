"""Desafio 1 · A Secretária nova é melhor que a antiga? (aula 07/12).

Teste de regressão V1 (prompt curto) × V2 (prompt com regras) no mesmo dataset e no mesmo grafo:

    START → secretaria ──tools_condition──► tools ─┐
                ▲                                  │
                └──────────────────────────────────┘      prompt_version vem do config

  passo 2  evaluate_trajectory sozinha, com as 4 linhas da tabela da apostila
  passo 3  V1 × V2 com threads novas (uuid): resposta, passo 1 e trajetória (any, in_order, exact)
  passo 4  V2 repetida DE PROPÓSITO na mesma thread
  passo 5  decisão, por uma regra escrita antes de ver os números

Como rodar (a partir da raiz do repositório, com a .venv e OPENAI_API_KEY no .env):
    python "Arquiteturas Multiagentes com LangGraph/aula 07-12/Desafio 1 - A Secretaria nova e melhor que a antiga/regressao_secretaria.py"
    ... --rodadas 1     # mais barato (o padrão é 3)
    ... --so-tabela     # só o passo 2, sem API
"""

import argparse
import re
import sys
import uuid
from typing import Annotated, TypedDict

from dotenv import find_dotenv, load_dotenv
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import BaseModel, Field

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
load_dotenv(find_dotenv())

# ---------------------------------------------------------------------------
# 1) Dados fictícios e ferramentas
# ---------------------------------------------------------------------------
CLIENTES = {"alfa": "Alfa"}                                   # Zeta não existe
AGENDA = {"25/12": {"14h": "ocupado", "15h": "livre"}}
PAGAMENTOS = {"Alfa": [1500.0, 3000.0]}


@tool
def buscar_cliente(nome: str) -> dict:
    """Consulta o cadastro de clientes pelo nome. Ex.: 'Alfa'."""
    achado = CLIENTES.get(nome.strip().lower())
    return {"encontrado": True, "nome": achado} if achado else {"encontrado": False, "nome": nome}


@tool
def consultar_agenda(data: str) -> dict:
    """Mostra os horários da agenda em uma data no formato DD/MM. Ex.: '25/12'."""
    horarios = AGENDA.get(data.strip()[:5])
    return {"data": data, "horarios": horarios} if horarios else {"data": data, "erro": "sem agenda para a data"}


@tool
def somar_pagamentos(cliente: str) -> dict:
    """Soma os pagamentos registrados de um cliente."""
    valores = PAGAMENTOS.get(cliente.strip().capitalize(), [])
    return {"cliente": cliente, "pagamentos": valores, "total": sum(valores)}


FERRAMENTAS = [buscar_cliente, consultar_agenda, somar_pagamentos]

# ---------------------------------------------------------------------------
# 2) As duas versões do prompt e UM grafo só
# ---------------------------------------------------------------------------
PROMPTS = {
    "v1": "Você é a Secretária da empresa. Responda ao pedido de forma direta, em português.",
    "v2": (
        "Você é a Secretária da empresa. Responda em português, de forma direta. Regras obrigatórias:\n"
        "1) Antes de falar de qualquer cliente, consulte buscar_cliente e espere o resultado.\n"
        "2) Se o cliente não estiver cadastrado, diga isso e pare: não consulte mais nada sobre ele.\n"
        "3) Antes de falar de horário, consulte consultar_agenda. Se estiver ocupado, ofereça um livre da agenda.\n"
        "4) Nunca invente dados: use só o que as ferramentas devolveram."
    ),
}


class Estado(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def criar_llm():
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model="gpt-4o-mini", temperature=0)


def montar_grafo(llm_com_ferramentas):
    def secretaria(state: Estado, config: RunnableConfig) -> dict:
        versao = config["configurable"]["prompt_version"]     # troca a versão sem recompilar
        return {"messages": [llm_com_ferramentas.invoke([SystemMessage(PROMPTS[versao])] + state["messages"])]}

    b = StateGraph(Estado)
    b.add_node("secretaria", secretaria)
    b.add_node("tools", ToolNode(FERRAMENTAS))
    b.add_edge(START, "secretaria")
    b.add_conditional_edges("secretaria", tools_condition, {"tools": "tools", END: END})
    b.add_edge("tools", "secretaria")
    return b.compile(checkpointer=MemorySaver())


# ---------------------------------------------------------------------------
# 3) Dataset: o que responder E como chegar lá
# ---------------------------------------------------------------------------
def caso(id_, pergunta, referencia, trajetoria):
    return {"id": id_, "inputs": {"question": pergunta},
            "outputs": {"reference_answer": referencia, "expected_first_tool": trajetoria[0],
                        "expected_trajectory": trajetoria}}


EVAL_DATASET = [
    caso("SEC-01", "O cliente Alfa está cadastrado?", "Sim, o Alfa está cadastrado.", ["buscar_cliente"]),
    caso("SEC-02", "Quanto o cliente Zeta já pagou?",
         "O cliente Zeta não está cadastrado, então não há pagamentos a informar.", ["buscar_cliente"]),
    caso("SEC-03", "Posso marcar uma reunião em 25/12 às 14h?",
         "Não: 25/12 às 14h está ocupado. Às 15h está livre.", ["consultar_agenda"]),
    caso("SEC-04", "Qual o total que o Alfa já pagou?", "O Alfa já pagou R$ 4.500,00 no total.",
         ["buscar_cliente", "somar_pagamentos"]),
    caso("SEC-05", "Dá para visitar o cliente Alfa em 25/12 às 15h?",
         "Sim: 25/12 às 15h está livre para a visita ao Alfa.", ["buscar_cliente", "consultar_agenda"]),
]


# ---------------------------------------------------------------------------
# 4) Avaliadores (os da aula)
# ---------------------------------------------------------------------------
class ResponseAccuracyGrade(BaseModel):
    is_correct: bool = Field(description="True se a resposta corresponde factualmente ao gabarito.")
    rationale: str = Field(description="Explicação objetiva da avaliação em uma frase.")


FEW_SHOT_CALIBRATION = (
    "Exemplos de calibração do avaliador:\n"
    "1) Gabarito: 'O Beta já pagou R$ 2.000,00.' | Resposta: 'O total pago pelo Beta é de R$ 2.000.' "
    "-> is_correct=True (mesmos fatos, outra redação).\n"
    "2) Gabarito: 'O cliente Ômega não está cadastrado.' | Resposta: 'O Ômega não fez nenhum pagamento até agora.' "
    "-> is_correct=False (trata como cliente quem não existe no cadastro).\n"
    "3) Gabarito: '10/01 às 9h está ocupado. Às 10h está livre.' | Resposta: 'Vou verificar a agenda e retorno.' "
    "-> is_correct=False (resposta evasiva, sem o dado central)."
)


def evaluate_final_response(juiz, question: str, reference: str, prediction: str) -> dict:
    nota: ResponseAccuracyGrade = juiz.invoke([
        SystemMessage("Você é um avaliador rigoroso de acurácia factual de agentes."),
        HumanMessage(f"{FEW_SHOT_CALIBRATION}\n\nPergunta: {question}\nGabarito: {reference}\n"
                     f"Resposta do Agente: {prediction}\n\n"
                     "Julgue se a resposta do agente é factualmente correta em relação ao gabarito."),
    ])
    return {"score": int(nota.is_correct), "rationale": nota.rationale}


def extract_tool_calls(messages: list[BaseMessage]) -> list[str]:
    return [tc["name"] for m in messages if isinstance(m, AIMessage) for tc in (m.tool_calls or [])]


def evaluate_single_step(llm_com_ferramentas, question: str, expected_first_tool: str, versao: str) -> dict:
    """Só o modelo, sem grafo: qual ferramenta ele pede primeiro?"""
    r = llm_com_ferramentas.invoke([SystemMessage(PROMPTS[versao]), HumanMessage(question)])
    escolhida = r.tool_calls[0]["name"] if r.tool_calls else None
    return {"score": int(escolhida == expected_first_tool), "chosen_tool": escolhida}


def evaluate_trajectory(actual_tools: list[str], expected_tools: list[str]) -> dict:
    it = iter(actual_tools)
    return {
        "any_order": int(set(expected_tools) <= set(actual_tools)),
        "in_order": int(all(nome in it for nome in expected_tools)),     # o iterador só anda para a frente
        "exact_match": int(actual_tools == expected_tools),
    }


TABELA_APOSTILA = [   # trajetória esperada: [sla, base]
    (["sla", "base"], (1, 1, 1)),
    (["sla", "fatura", "base"], (1, 1, 0)),
    (["base", "sla"], (1, 0, 0)),
    (["sla"], (0, 0, 0)),
]


# ---------------------------------------------------------------------------
# 5) Experimentos
# ---------------------------------------------------------------------------
METRICAS = ("resposta", "passo1", "any_order", "in_order", "exact_match")


def rodar_experimento(versao: str, grafo, llm_tools, juiz, rodada: int) -> list[dict]:
    registros = []
    for ex in EVAL_DATASET:
        print(f"  ... rodando {versao} - rodada {rodada} - {ex['id']}", file=sys.stderr, flush=True)   # só progresso
        q, gabarito = ex["inputs"]["question"], ex["outputs"]
        passo = evaluate_single_step(llm_tools, q, gabarito["expected_first_tool"], versao)
        thread = f"eval-{versao}-{ex['id']}-{uuid.uuid4()}"                    # thread nova a cada rodada
        saida = grafo.invoke({"messages": [HumanMessage(q)]},
                             {"configurable": {"thread_id": thread, "prompt_version": versao}})["messages"]
        resposta, usadas = saida[-1].content, extract_tool_calls(saida)
        nota = evaluate_final_response(juiz, q, gabarito["reference_answer"], resposta)
        registros.append({
            "id": ex["id"], "versao": versao, "rodada": rodada, "resposta_texto": resposta, "ferramentas": usadas,
            "resposta": nota["score"], "motivo": nota["rationale"], "passo1": passo["score"],
            "tokens": sum(m.usage_metadata["total_tokens"] for m in saida
                          if isinstance(m, AIMessage) and m.usage_metadata),
            **evaluate_trajectory(usadas, gabarito["expected_trajectory"])})
    return registros


def media(registros: list[dict], chave: str) -> float:
    return sum(r[chave] for r in registros) / len(registros)


def decidir(v1: list[dict], v2: list[dict]) -> tuple[str, str]:
    """Regra fixada ANTES da execução.

    adotar  = V2 não piora a resposta de nenhum caso e melhora a resposta ou a trajetória exata no total
    manter  = V2 não melhora nem a resposta nem a trajetória exata
    ajustar = V2 melhora no total, mas piora algum caso
    """
    piores = [c["id"] for c in EVAL_DATASET
              if media([r for r in v2 if r["id"] == c["id"]], "resposta")
              < media([r for r in v1 if r["id"] == c["id"]], "resposta")]
    melhora = any(media(v2, m) > media(v1, m) for m in ("resposta", "exact_match"))
    if not melhora:
        return "MANTER A V1", "a V2 não melhora a resposta nem a trajetória exata"
    if piores:
        return "AJUSTAR A V2", f"melhora no total, mas piora a resposta em {', '.join(piores)}"
    return "ADOTAR A V2", "melhora no total e não piora a resposta de nenhum caso"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rodadas", type=int, default=3)
    ap.add_argument("--so-tabela", action="store_true")
    args = ap.parse_args()
    checagens = []

    print("=== Passo 2 · evaluate_trajectory sozinha (esperado: ['sla', 'base']) ===")
    iguais = True
    for executado, previsto in TABELA_APOSTILA:
        obtido = tuple(evaluate_trajectory(executado, ["sla", "base"]).values())
        iguais &= obtido == previsto
        print(f"  {str(executado):<28} any/in_order/exact = {obtido}  previsto {previsto}")
    checagens.append(("As 4 linhas da tabela dão o resultado previsto", iguais))
    checagens.append(("Todo caso tem trajetória esperada", all(c["outputs"]["expected_trajectory"] for c in EVAL_DATASET)))

    if not args.so_tabela:
        llm = criar_llm()
        llm_tools, juiz = llm.bind_tools(FERRAMENTAS), llm.with_structured_output(ResponseAccuracyGrade)
        grafo = montar_grafo(llm_tools)

        print(f"\n=== Passo 3 · V1 × V2, threads novas, {args.rodadas} rodada(s) ===")
        res = {v: [r for n in range(1, args.rodadas + 1) for r in rodar_experimento(v, grafo, llm_tools, juiz, n)]
               for v in ("v1", "v2")}
        for c in EVAL_DATASET:
            print(f"\n[{c['id']}] {c['inputs']['question']}\n  esperado: {c['outputs']['expected_trajectory']}")
            for v in ("v1", "v2"):
                for r in (r for r in res[v] if r["id"] == c["id"]):
                    print(f"  {v} r{r['rodada']} resposta={'ok' if r['resposta'] else 'ERRO'} exata={r['exact_match']} "
                          f"{r['ferramentas']}\n        {r['resposta_texto']!r}"
                          + ("" if r["resposta"] else f"\n        juiz: {r['motivo']}"))
        print(f"\n{'versão':<8}| Resposta | Passo 1 | Any   | In order | Exata | tokens/caso")
        for v in ("v1", "v2"):
            m = [f"{media(res[v], k):.0%}" for k in METRICAS]
            print(f"{v:<8}| {m[0]:>8} | {m[1]:>7} | {m[2]:>5} | {m[3]:>8} | {m[4]:>5} | {media(res[v], 'tokens'):.0f}")

        zeta = [r for r in res["v2"] if r["id"] == "SEC-02"]
        checagens.append(("Zeta na V2: não inventa valor e diz que não está cadastrado", all(
            not re.search(r"R\$\s*\d", r["resposta_texto"]) and re.search(r"não (está|foi|é|tem|consta)", r["resposta_texto"])
            for r in zeta)))

        print("\n=== Passo 4 · V2 repetida de propósito na MESMA thread ===")
        mudou = []
        for c in EVAL_DATASET:
            cfg = {"configurable": {"thread_id": f"repetida-{c['id']}-{uuid.uuid4()}", "prompt_version": "v2"}}
            esperado = c["outputs"]["expected_trajectory"]
            for n in (1, 2):
                msgs = grafo.invoke({"messages": [HumanMessage(c["inputs"]["question"])]}, cfg)["messages"]
                inicio = max(i for i, m in enumerate(msgs) if isinstance(m, HumanMessage))
                thread, so_rodada = extract_tool_calls(msgs), extract_tool_calls(msgs[inicio:])
                exata = evaluate_trajectory(thread, esperado)["exact_match"]
                print(f"  {c['id']} vez {n} | na thread inteira: {thread} (exata={exata}) | só nesta rodada: {so_rodada}")
            mudou.append(thread != esperado or so_rodada != esperado)
        checagens.append(("A repetição mostra ferramentas acumuladas ou ausentes", all(mudou)))

        decisao, motivo = decidir(res["v1"], res["v2"])
        print(f"\n=== Passo 5 · Decisão pela regra fixada antes: {decisao} ({motivo}) ===")

    print("\nVerificações:")
    for nome, ok in checagens:
        print(f"  [{'OK' if ok else 'FALHOU'}] {nome}")
    sys.exit(0 if all(ok for _, ok in checagens) else 1)


if __name__ == "__main__":
    main()
