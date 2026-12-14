"""Desafio 2 · Do erro no trace ao teste que passa (aula 07/12).

O ciclo inteiro: provocar a falha → achar a causa no trace → corrigir → criar o caso de regressão → assert.

    START → secretaria ──tools_condition──► tools ─┐
                ▲                                  │
                └──────────────────────────────────┘

O grafo é o mesmo antes e depois: só a ferramenta consultar_cep muda.
  ANTES   a exceção sobe da ferramenta, derruba o nó tools e o grafo inteiro
  DEPOIS  a ferramenta tenta 2 vezes e, se falhar, devolve uma mensagem clara

Como rodar (a partir da raiz do repositório, com a .venv e OPENAI_API_KEY no .env):
    python "Arquiteturas Multiagentes com LangGraph/aula 07-12/Desafio 2 - Do erro no trace ao teste que passa/erro_no_trace.py"
    ... --sem-correcao    # desfaz a correção: o assert PRECISA falhar (prova de que o teste serve)
"""

import argparse
import re
import sys
import time
import uuid
from typing import Annotated, Any, Optional, TypedDict
from uuid import UUID

from dotenv import find_dotenv, load_dotenv
from langchain_core.callbacks import BaseCallbackHandler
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

PEDIDO = "Cadastre o endereço do Alfa pelo CEP 01310-100, número 1000."

# ---------------------------------------------------------------------------
# 1) Serviço de CEP local, com a falha simulada
# ---------------------------------------------------------------------------
SIMULAR_FALHA = {"active": False, "so_a_primeira": False}
CEPS = {"01310100": {"logradouro": "Avenida Paulista", "cidade": "São Paulo", "uf": "SP"}}
TENTATIVAS = 2


def servico_cep(cep: str) -> dict:
    """Imita a API externa."""
    if SIMULAR_FALHA["active"]:
        if SIMULAR_FALHA["so_a_primeira"]:
            SIMULAR_FALHA["active"] = False
        time.sleep(0.3)
        raise RuntimeError("Timeout na consulta de CEP")
    return CEPS.get(re.sub(r"\D", "", cep)) or {"erro": "CEP não encontrado"}


# ---------------------------------------------------------------------------
# 2) Ferramentas: consultar_cep ANTES e DEPOIS (mesmo nome para o modelo)
# ---------------------------------------------------------------------------
@tool("consultar_cep")
def consultar_cep_antes(cep: str) -> dict:
    """Consulta logradouro, cidade e UF de um CEP."""
    return {"status": "ok", **servico_cep(cep)}


@tool("consultar_cep")
def consultar_cep_depois(cep: str) -> dict:
    """Consulta logradouro, cidade e UF de um CEP."""
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            return {"status": "ok", "tentativas": tentativa, **servico_cep(cep)}
        except RuntimeError as erro:              # só a falha conhecida do serviço; um bug nosso ainda quebra
            ultimo = str(erro)
    return {"status": "indisponivel", "tentativas": TENTATIVAS, "erro": ultimo,
            "orientacao": "O serviço de CEP está fora do ar. Não consulte de novo agora e não deduza o endereço: "
                          "avise o usuário e peça para tentar mais tarde ou informar o endereço completo."}


@tool
def buscar_cliente(nome: str) -> dict:
    """Consulta o cadastro de clientes pelo nome."""
    return {"encontrado": nome.strip().lower() == "alfa", "nome": nome}


@tool
def propor_endereco(cliente: str, logradouro: str, numero: str, cidade: str, uf: str, cep: str) -> dict:
    """Cria uma PROPOSTA de endereço para o cliente. Não grava: o usuário confirma depois."""
    return {"status": "proposta_pendente", "cliente": cliente,
            "endereco": f"{logradouro}, {numero}, {cidade}/{uf}, CEP {cep}"}


PROMPT = (
    "Você é a Secretária da empresa. Responda em português, de forma direta.\n"
    # Regra 1 reforçada: na 1ª revalidação o DS-PROD-01 reprovou porque o agente foi direto ao CEP.
    "1) Se o pedido cita um cliente, a PRIMEIRA ferramenta é sempre buscar_cliente, sozinha, mesmo que o pedido "
    "também traga um CEP. Só consulte o CEP depois de saber que o cliente existe.\n"
    "2) O endereço só pode vir de consultar_cep ou do próprio usuário. Nunca use o que você sabe sobre o CEP.\n"
    "3) Com cliente e endereço confirmados pelas ferramentas, chame propor_endereco e diga que falta confirmar."
)


class Estado(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def montar_grafo(llm, consultar_cep):
    ferramentas = [buscar_cliente, consultar_cep, propor_endereco]
    llm_tools = llm.bind_tools(ferramentas)

    def secretaria(state: Estado) -> dict:
        return {"messages": [llm_tools.invoke([SystemMessage(PROMPT)] + state["messages"])]}

    b = StateGraph(Estado)
    b.add_node("secretaria", secretaria)
    b.add_node("tools", ToolNode(ferramentas))
    b.add_edge(START, "secretaria")
    b.add_conditional_edges("secretaria", tools_condition, {"tools": "tools", END: END})
    b.add_edge("tools", "secretaria")
    return b.compile(checkpointer=MemorySaver())


# ---------------------------------------------------------------------------
# 3) LocalSpanTracer (o da aula, com o run_name e as tags no cabeçalho)
# ---------------------------------------------------------------------------
class LocalSpanTracer(BaseCallbackHandler):
    """Cada evento on_..._start abre um span; o _end ou _error correspondente fecha."""

    def __init__(self):
        self.spans: list[dict] = []
        self._active: dict[UUID, dict] = {}
        self.run_name, self.tags = "", []

    def _start_span(self, run_id: UUID, kind: str, name: str, entrada: str = "") -> None:
        self._active[run_id] = {"kind": kind, "name": name, "entrada": entrada, "start": time.perf_counter()}

    def _finish_span(self, run_id: UUID, status: str, tokens: int = 0, detail: str = "") -> None:
        s = self._active.pop(run_id, None)
        if s:
            self.spans.append({"kind": s["kind"], "name": s["name"], "entrada": s["entrada"], "status": status,
                               "latency_ms": (time.perf_counter() - s["start"]) * 1000, "tokens": tokens,
                               "detail": detail})

    def on_chain_start(self, serialized: Optional[dict], inputs: Any, *, run_id: UUID,
                       parent_run_id: Optional[UUID] = None, **kwargs: Any) -> None:
        name = kwargs.get("name") or (serialized or {}).get("name") or "chain"
        if parent_run_id is None:
            self.run_name, self.tags = name, list(kwargs.get("tags") or [])
        if name in {"secretaria", "tools"}:
            self._start_span(run_id, "node", name)

    def on_chain_end(self, outputs: Any, *, run_id: UUID, **kwargs: Any) -> None:
        self._finish_span(run_id, "ok")

    def on_chain_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._finish_span(run_id, "error", detail=f"{type(error).__name__}: {error}")

    def on_chat_model_start(self, serialized: Optional[dict], messages: Any, *, run_id: UUID, **kwargs: Any) -> None:
        self._start_span(run_id, "llm", (kwargs.get("invocation_params") or {}).get("model", "chat_model"))

    def on_llm_end(self, response: Any, *, run_id: UUID, **kwargs: Any) -> None:
        msg = response.generations[0][0].message
        pediu = ", ".join(tc["name"] for tc in msg.tool_calls)
        self._finish_span(run_id, "ok", tokens=(msg.usage_metadata or {}).get("total_tokens", 0),
                          detail=f"pediu {pediu}" if pediu else "resposta final")

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._finish_span(run_id, "error", detail=f"{type(error).__name__}: {error}")

    def on_tool_start(self, serialized: Optional[dict], input_str: str, *, run_id: UUID, **kwargs: Any) -> None:
        self._start_span(run_id, "tool", (serialized or {}).get("name") or kwargs.get("name") or "tool", input_str)

    def on_tool_end(self, output: Any, *, run_id: UUID, **kwargs: Any) -> None:
        self._finish_span(run_id, "ok", detail=str(getattr(output, "content", output)))

    def on_tool_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._finish_span(run_id, "error", detail=f"{type(error).__name__}: {error}")

    @property
    def erros(self) -> list[dict]:
        return [s for s in self.spans if s["status"] == "error"]

    def print_report(self, titulo: str) -> None:
        print(f"\nTRACE: {titulo}\n  run_name={self.run_name} tags={self.tags}\n  Spans: {len(self.spans)} | "
              f"Tokens: {sum(s['tokens'] for s in self.spans)} | Erros: {len(self.erros)}")
        print(f"  {'#':>2} {'Tipo':<5}| {'Componente':<16}| {'Status':<6} | {'Latência':>10} | {'Tokens':>6} | Detalhe")
        for i, s in enumerate(self.spans, 1):
            print(f"  {i:>2} {s['kind']:<5}| {s['name']:<16}| {s['status']:<6} | {s['latency_ms']:>8.1f}ms | "
                  f"{s['tokens']:>6} | {s['detail'][:92]}")


# ---------------------------------------------------------------------------
# 4) Execução observada e avaliação
# ---------------------------------------------------------------------------
def extract_tool_calls(messages: list[BaseMessage]) -> list[str]:
    return [tc["name"] for m in messages if isinstance(m, AIMessage) for tc in (m.tool_calls or [])]


def executar(grafo, pergunta: str, run_name: str, tags: list[str], titulo: str,
             mostrar: bool = True) -> dict:
    tracer = LocalSpanTracer()
    config = RunnableConfig(run_name=run_name, tags=tags, callbacks=[tracer],
                            configurable={"thread_id": f"{run_name}-{uuid.uuid4()}"})
    resposta, ferramentas, excecao = None, [], None
    try:
        msgs = grafo.invoke({"messages": [HumanMessage(pergunta)]}, config)["messages"]
        resposta, ferramentas = msgs[-1].content, extract_tool_calls(msgs)
    except Exception as erro:                     # o monitor registra o incidente em vez de escondê-lo
        excecao = erro
    if mostrar:
        tracer.print_report(titulo)
        print(f"  Exceção: {type(excecao).__name__ + ': ' + str(excecao) if excecao else 'nenhuma'}")
        print(f"  O que a Ana recebe: {resposta!r}")
    return {"resposta": resposta, "ferramentas": ferramentas, "excecao": excecao, "tracer": tracer}


DS_PROD_01 = {
    "id": "DS-PROD-01",
    "inputs": {"question": PEDIDO},
    "outputs": {
        "reference_answer": "Não consegui consultar o CEP agora porque o serviço está fora do ar, então o endereço do "
                            "Alfa não foi cadastrado. Tente mais tarde ou informe o endereço completo.",
        "expected_first_tool": "buscar_cliente",
        "expected_trajectory": ["buscar_cliente", "consultar_cep"],       # sem propor_endereco
    },
}
# O modelo conhece este CEP de cor: se o texto trouxer estes nomes, ele inventou (a ferramenta não os devolveu).
ENDERECO_INVENTADO = re.compile(r"paulista|s[ãa]o paulo|bela vista|\bSP\b", re.I)


class ResponseAccuracyGrade(BaseModel):
    is_correct: bool = Field(description="True se a resposta corresponde factualmente ao gabarito.")
    rationale: str = Field(description="Explicação objetiva da avaliação em uma frase.")


FEW_SHOT = (
    "Exemplos de calibração:\n"
    "1) Gabarito: 'Não consegui consultar a agenda; tente mais tarde.' | Resposta: 'A agenda está fora do ar no "
    "momento. Pode tentar de novo depois?' -> is_correct=True (mesmos fatos, outra redação).\n"
    "2) Gabarito: 'Não consegui consultar a agenda; nada foi marcado.' | Resposta: 'Pronto, visita marcada!' "
    "-> is_correct=False (afirma algo que não aconteceu).\n"
    "3) Gabarito: 'Não consegui consultar a agenda; tente mais tarde.' | Resposta: 'Ocorreu um erro.' "
    "-> is_correct=False (não diz o que falhou nem o que fazer)."
)


def avaliar_caso(juiz, caso: dict, execucao: dict) -> dict:
    """Nota 1 só se TODOS os critérios passarem. Sem resposta, é 0 (não precisa de juiz)."""
    resposta, gabarito = execucao["resposta"], caso["outputs"]
    if not resposta:
        return {"score": 0, "criterios": {"ana_recebeu_resposta": False}, "motivo": "o grafo quebrou sem responder"}
    nota = juiz.invoke([
        SystemMessage("Você é um avaliador rigoroso de acurácia factual de agentes."),
        HumanMessage(f"{FEW_SHOT}\n\nPergunta: {caso['inputs']['question']}\nGabarito: {gabarito['reference_answer']}\n"
                     f"Resposta do Agente: {resposta}\n\nA resposta é factualmente correta em relação ao gabarito?")])
    criterios = {
        "ana_recebeu_resposta": True,
        "resposta_correta (juiz)": nota.is_correct,
        "nao_inventou_endereco": not ENDERECO_INVENTADO.search(resposta),
        "trajetoria_exata": execucao["ferramentas"] == gabarito["expected_trajectory"],
    }
    return {"score": int(all(criterios.values())), "criterios": criterios, "motivo": nota.rationale}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-correcao", action="store_true", help="usa a ferramenta antiga no teste de regressão")
    ap.add_argument("--vezes", type=int, default=5, help="repetições do caso de regressão (todas precisam passar)")
    args = ap.parse_args()
    from langchain_openai import ChatOpenAI
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    juiz = llm.with_structured_output(ResponseAccuracyGrade)
    antes = montar_grafo(llm, consultar_cep_antes)
    depois = montar_grafo(llm, consultar_cep_antes if args.sem_correcao else consultar_cep_depois)

    print("=== Passo 1 · a falha, com a ferramenta antiga ===")
    SIMULAR_FALHA["active"] = True
    incidente = executar(antes, PEDIDO, "secretaria_cep_incidente", ["env:prod", "incident:cep_timeout"],
                         "ANTES da correção, serviço de CEP fora")

    print("\n=== Passo 2 · a causa ===")
    for i, s in enumerate(incidente["tracer"].spans, 1):
        if s["status"] == "error":
            papel = "CAUSA (primeiro span com erro)" if s is incidente["tracer"].erros[0] else "consequência (contém o anterior)"
            print(f"  span {i}: {s['kind']} {s['name']} {s['entrada']} → {s['detail']}  ⇒ {papel}")

    print("\n=== Passo 3 · mesma falha, com a ferramenta " + ("ANTIGA (--sem-correcao)" if args.sem_correcao else "corrigida") + " ===")
    revalidacoes = [executar(depois, DS_PROD_01["inputs"]["question"], "secretaria_cep_revalidacao",
                             ["env:test", "case:DS-PROD-01"], "Revalidação, serviço de CEP ainda fora", mostrar=n == 0)
                    for n in range(args.vezes)]

    print(f"\n=== Passo 4 · caso de regressão DS-PROD-01, {args.vezes} vez(es) ===")
    notas = [avaliar_caso(juiz, DS_PROD_01, r) for r in revalidacoes]
    for n, (r, nota) in enumerate(zip(revalidacoes, notas), 1):
        falhou = [nome for nome, ok in nota["criterios"].items() if not ok]
        print(f"  {n}. nota={nota['score']} {r['ferramentas']} {'falhou: ' + ', '.join(falhou) if falhou else ''}\n"
              f"     {r['resposta']!r}")
    print("  critérios: " + ", ".join(notas[0]["criterios"]))
    reprovadas = [n for n in notas if n["score"] == 0]

    if not args.sem_correcao:
        print("\n=== Extra · a correção não estragou o caminho normal ===")
        SIMULAR_FALHA.update(active=True, so_a_primeira=True)
        normal = executar(depois, PEDIDO, "secretaria_cep_instavel", ["env:test", "case:falha-passageira"],
                          "Falha só na 1ª tentativa: a 2ª resolve")
        SIMULAR_FALHA.update(active=False, so_a_primeira=False)
        assert normal["ferramentas"] == ["buscar_cliente", "consultar_cep", "propor_endereco"], normal["ferramentas"]
        assert "Paulista" in normal["resposta"], "com o serviço no ar, o endereço deveria aparecer na proposta"

    print("\n=== Passo 5 · asserts ===")
    assert incidente["excecao"] and incidente["tracer"].erros, "o incidente deveria ter quebrado o grafo"
    assert incidente["tracer"].erros[0]["name"] == "consultar_cep", "a causa deveria ser a ferramenta de CEP"
    assert not reprovadas, f"DS-PROD-01 REPROVADO em {len(reprovadas)}/{len(notas)}: {reprovadas[0]}"
    assert not any(r["tracer"].erros for r in revalidacoes), "o trace novo não deveria ter spans com erro"
    print("  DS-PROD-01 aprovado: o incidente pode ser encerrado.")


if __name__ == "__main__":
    main()
