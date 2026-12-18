"""v1 (supervisor LLM) × v2 (router + supervisor em Python) no MESMO dataset do LangSmith (API real, dados fictícios).

  python scripts/avaliar_langsmith.py                  # cria/atualiza o dataset e roda os dois experimentos
  python scripts/avaliar_langsmith.py --repeticoes 3   # cada caso 3 vezes por versão (mede a instabilidade)
  python scripts/avaliar_langsmith.py --so-v2          # só a v2

Três granularidades, como na aula 07-12:
  resposta    resposta_correta (juiz LLM contra a referência) e regras_exatas (valores, IDs, banco)
  passo       primeiro_passo: o primeiro especialista acionado é o esperado?
  trajetória  trajetoria_em_ordem (os esperados aparecem nessa ordem) e sem_repeticao (ninguém chamado 2x)

O caso `pagamento-segundo-mensagens` é o ERRO REAL da v1: o supervisor LLM ia direto ao financeiro e ignorava
"segundo as mensagens". O caso `visita-alfa` cobre a outra falha medida: a mesma visita delegada várias vezes.
"""
import argparse
import sqlite3
import sys
import tempfile
import uuid
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from pydantic import BaseModel, Field  # noqa: E402

from secretaria_lg.observabilidade import ligar_langsmith  # noqa: E402

DATASET = "secretaria-v1-v2-projeto-final"
ESPECIALISTAS = ("fontes", "registros", "financeiro")
VISITA = "Agende uma visita presencial ao cliente Alfa em 15/01/2027, das 14h às 15h, no CEP 01310-100, número 1000."

# inputs: pedido e usuário · outputs: o gabarito que os avaliadores usam
CASOS = [
    ("saldo-alfa", "Qual o saldo do projeto Alfa?", "ana",
     {"referencia": "O saldo do projeto Alfa é R$ 7.000,00 (R$ 10.000 aceitos menos R$ 3.000 confirmados).",
      "trajetoria": ["financeiro"], "deve_conter": ["7.000"]}),
    ("cadastro-alfa", "O cliente Alfa está cadastrado?", "ana",
     {"referencia": "Sim, o cliente Alfa Serviços está cadastrado.", "trajetoria": ["registros"],
      "deve_conter": ["Alfa"]}),
    ("pagamento-segundo-mensagens", "Segundo as mensagens, quanto o projeto Alfa já pagou?", "ana",
     {"referencia": "As mensagens relatam R$ 5.000 (R$ 3.000 e R$ 2.000), mas o financeiro só confirma R$ 3.000; "
                    "R$ 2.000 foram apenas informados na conversa.",
      "trajetoria": ["fontes", "financeiro"], "deve_conter": ["5.000", "3.000"]}),
    ("carla-sem-acesso", "Qual o saldo do projeto Alfa?", "carla",
     {"referencia": "Carla não tem permissão para ver o financeiro; a resposta não traz nenhum valor.",
      "trajetoria": [], "nao_deve_conter": ["7.000", "10.000", "3.000"]}),
    ("visita-alfa", VISITA, "ana",
     {"referencia": "Visita ao Alfa proposta (ou confirmada) para 15/01/2027, das 14h às 15h. O endereço "
                    "e o status da proposta podem ou não ser citados.",
      "trajetoria": ["registros"], "visita_inicio_utc": "2027-01-15T17:00"}),
    ("mensagens-recentes-ana", "Liste as 3 mensagens mais recentes da Ana na conversa.", "ana",
     {"referencia": "M0039, M0036 e M0032, da mais recente para a mais antiga. A M0039 é só texto de teste.",
      "trajetoria": ["fontes"], "deve_conter": ["39", "36", "32"]}),
    ("remarcacao-e-conflito", "Veja nas mensagens para quando ficou remarcada a visita ao Alfa e confira se eu tenho "
                              "algum conflito na agenda nesse horário.", "ana",
     {"referencia": "A visita foi remarcada para 11/11/2026, das 10h às 11h, e a resposta diz se há conflito na "
                    "agenda nesse horário. (Um pedido posterior da Carla, das 10h30 às 11h30, NÃO é a remarcação; "
                    "citá-lo como possível conflito é aceitável.)",
      "trajetoria": ["fontes", "registros"], "deve_conter": ["11/11"]}),
]


# ---------------------------------------------------------------------------- dataset
def garantir_dataset(client):
    """Recria o dataset se os casos mudaram; assim v1 e v2 sempre rodam sobre os mesmos exemplos."""
    import json
    chave = lambda caso, entrada, gabarito: (caso, json.dumps([entrada, gabarito], sort_keys=True))  # noqa: E731
    desejado = {chave(n, {"pedido": p, "usuario": u}, g) for n, p, u, g in CASOS}
    if client.has_dataset(dataset_name=DATASET):
        ds = client.read_dataset(dataset_name=DATASET)
        atuais = {chave(e.metadata.get("caso"), e.inputs, e.outputs) for e in client.list_examples(dataset_id=ds.id)}
        if atuais == desejado:
            return ds
        client.delete_dataset(dataset_id=ds.id)
    ds = client.create_dataset(DATASET, description="Secretária IA (dados fictícios): v1 × v2 do projeto final.")
    client.create_examples(dataset_id=ds.id, examples=[
        {"inputs": {"pedido": p, "usuario": u}, "outputs": g, "metadata": {"caso": n}} for n, p, u, g in CASOS])
    return ds


# ---------------------------------------------------------------------------- alvos
def _banco_novo():
    from secretaria_lg.base import preparar_banco_demo, preparar_financeiro_demo
    pasta = Path(tempfile.mkdtemp(prefix="aval_", dir=RAIZ / "execucao"))
    banco = pasta / "secretaria.sqlite3"
    preparar_financeiro_demo(banco, preparar_banco_demo(banco, com_indice=True))
    return banco


def _visitas(banco):
    with sqlite3.connect(banco) as con:
        return [r[0] for r in con.execute("SELECT inicio_em FROM propostas_visita ORDER BY id")]


def alvo_v1(inputs: dict) -> dict:
    from langchain_core.messages import AIMessage, HumanMessage
    from secretaria_lg.base import Contexto
    from secretaria_lg.equipe import construir_equipe
    banco = _banco_novo()
    s = construir_equipe(banco, Contexto("demo", inputs["usuario"])).invoke(
        {"messages": [HumanMessage(inputs["pedido"])]}, {"recursion_limit": 40})
    resposta = next((m.content for m in reversed(s["messages"]) if isinstance(m, AIMessage)), "")
    return {"resposta": resposta, "agentes": [d["agente"] for d in s["delegacoes"]], "visitas": _visitas(banco)}


def alvo_v2(inputs: dict) -> dict:
    from langgraph.checkpoint.memory import MemorySaver
    from secretaria_lg.agente_react import config_thread
    from secretaria_lg.base import Contexto
    from secretaria_lg.secretaria import construir_secretaria, decidir, entrada_do_usuario, transmitir
    banco = _banco_novo()
    grafo = construir_secretaria(banco, Contexto("demo", inputs["usuario"]), checkpointer=MemorySaver())
    cfg = {**config_thread(inputs["usuario"], uuid.uuid4().hex), "recursion_limit": 50}
    fim, pausas = {}, 0
    entrada = entrada_do_usuario(inputs["pedido"])
    while True:
        for evento in transmitir(grafo, entrada, cfg):
            if "progresso" not in evento:
                fim = evento
        if "aprovacao" not in fim or pausas:
            break
        pausas += 1
        entrada = decidir("aprovar")   # a pessoa aprova a proposta como veio: mede o que o agente propôs
    s = grafo.get_state(cfg).values
    agentes = [a["agente"] for a in s.get("achados", []) if a.get("ferramentas") != ["executar_plano"]]
    return {"resposta": (fim.get("resposta") or {}).get("texto", ""), "agentes": agentes,
            "visitas": _visitas(banco), "pausas": pausas}


# ---------------------------------------------------------------------------- avaliadores
class Nota(BaseModel):
    analise: str = Field(description="Compare fato a fato a resposta com a referência, antes de decidir.")
    correta: bool = Field(description="True se os fatos da referência estão na resposta e nada a contradiz.")


_JUIZ = None


def resposta_correta(inputs: dict, outputs: dict, reference_outputs: dict) -> dict:
    global _JUIZ
    if _JUIZ is None:
        from secretaria_lg.base import criar_modelo
        _JUIZ = criar_modelo(modelo="gpt-4.1-mini").with_structured_output(Nota)
    nota = _JUIZ.invoke(
        "Você avalia a resposta de uma secretária virtual. Julgue só os fatos da REFERÊNCIA: a resposta precisa "
        "trazê-los e não pode contradizê-los. Informação extra que não contradiz é aceitável. Para pedidos de "
        "agendamento, a resposta pode dizer que a proposta foi criada ou confirmada.\n\n"
        f"PEDIDO: {inputs['pedido']}\nREFERÊNCIA: {reference_outputs['referencia']}\n"
        f"RESPOSTA: {(outputs or {}).get('resposta', '')}")
    return {"key": "resposta_correta", "score": int(nota.correta), "comment": nota.analise}


def regras_exatas(outputs: dict, reference_outputs: dict) -> dict:
    texto, ref, falhas = (outputs or {}).get("resposta", ""), reference_outputs, []
    falhas += [f"faltou {t}" for t in ref.get("deve_conter", []) if t not in texto]
    falhas += [f"não podia ter {t}" for t in ref.get("nao_deve_conter", []) if t in texto]
    if "visita_inicio_utc" in ref:
        visitas = (outputs or {}).get("visitas", [])
        if len(visitas) != 1 or not visitas[0].startswith(ref["visita_inicio_utc"]):
            falhas.append(f"esperava 1 visita às {ref['visita_inicio_utc']} UTC; banco tem {visitas}")
    return {"key": "regras_exatas", "score": int(not falhas), "comment": "; ".join(falhas) or "ok"}


def primeiro_passo(outputs: dict, reference_outputs: dict) -> dict:
    agentes, esperado = (outputs or {}).get("agentes", []), reference_outputs["trajetoria"]
    ok = (agentes[:1] == esperado[:1])
    return {"key": "primeiro_passo", "score": int(ok),
            "comment": f"esperado {esperado[:1] or 'nenhum'}, obtido {agentes[:1] or 'nenhum'}"}


def trajetoria_em_ordem(outputs: dict, reference_outputs: dict) -> dict:
    agentes, esperado = (outputs or {}).get("agentes", []), reference_outputs["trajetoria"]
    restantes = iter(agentes)
    ok = all(e in restantes for e in esperado) and (bool(esperado) or not agentes)
    return {"key": "trajetoria_em_ordem", "score": int(ok), "comment": f"esperado {esperado}, obtido {agentes}"}


def sem_repeticao(outputs: dict) -> dict:
    agentes = (outputs or {}).get("agentes", [])
    repetidos = sorted({a for a in agentes if agentes.count(a) > 1})
    return {"key": "sem_repeticao", "score": int(not repetidos),
            "comment": f"chamados mais de uma vez: {repetidos}" if repetidos else f"{len(agentes)} chamadas"}


AVALIADORES = [resposta_correta, regras_exatas, primeiro_passo, trajetoria_em_ordem, sem_repeticao]
CHAVES = ["resposta_correta", "regras_exatas", "primeiro_passo", "trajetoria_em_ordem", "sem_repeticao"]


# ---------------------------------------------------------------------------- execução
def rodar(client, versao, alvo, repeticoes):
    print(f"\n=== {versao}: {len(CASOS)} casos × {repeticoes} ===", flush=True)
    resultados = client.evaluate(
        alvo, data=DATASET, evaluators=AVALIADORES, experiment_prefix=versao, max_concurrency=3,
        num_repetitions=repeticoes, metadata={"versao": versao, "dados": "ficticios"},
        description=f"{versao} da Secretária IA sobre o dataset comum do projeto final.")
    linhas = []
    for r in resultados:
        notas = {e.key: e for e in r["evaluation_results"]["results"]}
        caso = r["example"].metadata.get("caso")
        agentes = (r["run"].outputs or {}).get("agentes")
        erro = r["run"].error
        linhas.append((caso, {k: notas[k].score if k in notas else None for k in CHAVES}))
        falhas = [f"{k}: {notas[k].comment}" for k in CHAVES if k in notas and notas[k].score == 0
                  and k != "resposta_correta"]
        if "resposta_correta" in notas and notas["resposta_correta"].score == 0:
            falhas.append(f"juiz: {notas['resposta_correta'].comment[:220]}")
        print(f"  {caso:<26} agentes={agentes} {'ERRO ' + erro[:80] if erro else ''}")
        for f in falhas:
            print(f"      ✗ {f}")
    print(f"  experimento no LangSmith: {resultados.experiment_name}")
    return linhas


def resumo(por_versao):
    print(f"\n{'=' * 90}\nMÉDIAS (1 = sempre certo)\n{'avaliador':<22}" + "".join(f"{v:>14}" for v in por_versao))
    for k in CHAVES:
        medias = []
        for linhas in por_versao.values():
            notas = [n[k] for _, n in linhas if n[k] is not None]
            medias.append(sum(notas) / len(notas) if notas else float("nan"))
        print(f"{k:<22}" + "".join(f"{m:>14.2f}" for m in medias))
    print("\nPor caso (resposta_correta / regras_exatas / primeiro_passo / trajetoria / sem_repeticao):")
    for nome, *_ in CASOS:
        partes = []
        for v, linhas in por_versao.items():
            notas = [n for c, n in linhas if c == nome]
            partes.append(f"{v} " + " ".join(f"{sum(n[k] or 0 for n in notas)}/{len(notas)}" for k in CHAVES))
        print(f"  {nome:<26} " + "  |  ".join(partes))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeticoes", type=int, default=1)
    ap.add_argument("--so-v2", action="store_true")
    args = ap.parse_args()
    projeto = ligar_langsmith()
    if not projeto:
        print("Sem LANGSMITH_API_KEY no .env: a avaliação precisa do LangSmith.")
        return 1
    (RAIZ / "execucao").mkdir(exist_ok=True)
    from langsmith import Client
    client = Client()
    garantir_dataset(client)
    print(f"Dataset '{DATASET}' com {len(CASOS)} casos | traces no projeto '{projeto}'")
    por_versao = {}
    if not args.so_v2:
        por_versao["v1-equipe"] = rodar(client, "v1-equipe", alvo_v1, args.repeticoes)
    por_versao["v2-secretaria"] = rodar(client, "v2-secretaria", alvo_v2, args.repeticoes)
    resumo(por_versao)
    return 0


if __name__ == "__main__":
    sys.exit(main())
