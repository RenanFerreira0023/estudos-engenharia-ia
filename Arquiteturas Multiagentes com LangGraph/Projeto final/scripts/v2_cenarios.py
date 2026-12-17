"""Cenários do fluxograma na v2 (API real, dados fictícios). Cada um usa um banco novo.

  python scripts/v2_cenarios.py                 # todos
  python scripts/v2_cenarios.py --caso 2 3      # só os cenários 2 e 3
  python scripts/v2_cenarios.py --diagrama      # Mermaid do grafo, sem custo

A numeração é a do fluxograma (docs/fluxo_secretaria_multiagente.html).
"""
import argparse
import shutil
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from langchain_core.messages import AIMessage  # noqa: E402

from secretaria_lg.agente_react import abrir_checkpointer, config_thread  # noqa: E402
from secretaria_lg.atendimento import Atendimento  # noqa: E402
from secretaria_lg.base import (  # noqa: E402
    Agenda, Banco, Contexto, criar_modelo, escrever_conversa_gama, preparar_banco_demo, preparar_financeiro_demo)
from secretaria_lg.medicao import Medidor  # noqa: E402
from secretaria_lg.secretaria import construir_secretaria, decidir, entrada_do_usuario, transmitir  # noqa: E402

PASTA = RAIZ / "execucao" / "v2"
ANA, CARLA = Contexto("demo", "ana"), Contexto("demo", "carla")
DIA = datetime.now() + timedelta(days=14)
DIA_GAMA = datetime.now() + timedelta(days=21)
D_BR, D_ISO = DIA.strftime("%d/%m/%Y"), DIA.strftime("%Y-%m-%d")
VISITA = (f"Agende uma visita presencial ao cliente Alfa em {D_BR}, das 14h às 15h, no CEP 01310-100, número 1000.")


class RedatorSabotado:
    """Cenário 5: a 1ª resposta traz um fato inventado DE PROPÓSITO, para ver se o auditor real percebe."""

    def __init__(self, texto):
        self.texto, self.real, self.usado = texto, criar_modelo(), False

    def invoke(self, mensagens, *args, **kwargs):
        if not self.usado:
            self.usado = True
            return AIMessage(content=self.texto)
        return self.real.invoke(mensagens, *args, **kwargs)


def agenda(banco):
    with Banco(banco) as b:
        return Agenda(b).listar_agenda(ANA)


def marcar_visita(banco):
    with Banco(banco) as b:
        a = Agenda(b)
        p = a.propor_visita(ANA, 1, f"{D_ISO}T10:00:00-03:00", f"{D_ISO}T11:00:00-03:00",
                            {"logradouro": "Avenida Paulista", "numero": "1000", "cidade": "São Paulo", "uf": "SP"})
        a.confirmar_visita(ANA, p["proposta_id"])


def rodar(nome, pedidos, confere, criterio, ctx=ANA, indice=False, gama=False, preparar=None, decisao=None, **kw):
    pasta = PASTA / nome
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True)
    banco = pasta / "secretaria.sqlite3"
    extra = escrever_conversa_gama(pasta, DIA_GAMA) if gama else None
    preparar_financeiro_demo(banco, preparar_banco_demo(banco, com_indice=indice, conversa_extra=extra))
    if preparar:
        preparar(banco)
    antes = total_linhas(banco)
    cp = abrir_checkpointer(pasta / "checkpoints.sqlite3")
    grafo, medidor = construir_secretaria(banco, ctx, checkpointer=cp, **kw), Medidor()
    cfg = {**config_thread(ctx.usuario_id, nome), "callbacks": [medidor], "recursion_limit": 50,
           "run_name": f"v2-{nome}", "tags": ["v2", nome]}
    print(f"\n{'=' * 90}\n[{nome}] usuário: {ctx.usuario_id}")
    t0, fim, pausas = time.perf_counter(), {}, []
    for entrada in [entrada_do_usuario(p) for p in pedidos] + ([decisao] if decisao else []):
        if isinstance(entrada, dict):
            print(f"PEDIDO: {entrada['messages'][0].content}")
        else:
            print(f"DECISÃO DA PESSOA: {entrada.resume}  (antes dela, agenda = {agenda(banco)})")
        for evento in transmitir(grafo, entrada, cfg):
            if "progresso" in evento:
                print(f"  ... {evento['progresso']}")
            else:
                fim = evento
        if "aprovacao" in fim:
            pausas.append(fim["aprovacao"]["propostas"])
            print(f"  PAUSA: {fim['aprovacao']['pergunta']}")
            for p in fim["aprovacao"]["propostas"]:
                print(f"    - {p['descricao']}")
    s = grafo.get_state(cfg).values
    cp.conn.close()
    for t in s["trilha"]:
        print(f"  {t['de']} → {t['para']}: {t['motivo']}")
    for a in s["achados"]:
        print(f"  [{a['agente']}] ferramentas={a['ferramentas']} fontes={[f['id'] for f in a['fontes']]}")
    for t in s["tarefas_a2a"]:
        print(f"  A2A {t['task_id']} {t['sender']} → {t['recipient']} ({t['skill_id']}): {' → '.join(t['estados'])}")
        for h in t["history"]:
            print(f"      {h['to_state']}: {h['note']}")
    if s["conferencia"]:
        print(f"  CONSENSO: {s['conferencia'].get('consenso')}")
    if s["auditoria"]:
        print(f"  AUDITORIA: {s['auditoria']} | voltas: {s['voltas']}")
    r = fim.get("resposta") or {}
    print(f"RESPOSTA: {r.get('texto')}\n  fontes citadas: {[f['id'] for f in r.get('fontes', [])]} | avisos: {r.get('avisos')}")
    s["pausas"], s["antes"] = pausas, antes
    try:
        ok = bool(confere(s, r, banco))
    except (TypeError, KeyError, IndexError):      # faltou algo que o cenário exigia
        ok = False
    print(f"CHECAGEM: {'OK' if ok else 'FALHOU'} ({criterio})")
    print(f"CUSTO: {medidor.chamadas_llm} chamadas, {medidor.tokens} tokens, {time.perf_counter() - t0:.1f}s", flush=True)
    return nome, ok, medidor.chamadas_llm, medidor.tokens, time.perf_counter() - t0


def duas_mensagens():
    """Cenário 6: a segunda mensagem chega 1 s depois, com a primeira ainda rodando."""
    pasta = PASTA / "c06-double-texting"
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True)
    banco = pasta / "secretaria.sqlite3"
    preparar_financeiro_demo(banco, preparar_banco_demo(banco))
    cp, medidor, t0 = abrir_checkpointer(pasta / "checkpoints.sqlite3"), Medidor(), time.perf_counter()
    at = Atendimento(construir_secretaria(banco, ANA, checkpointer=cp))
    cfg = {**config_thread("ana", "c06"), "callbacks": [medidor], "run_name": "v2-c06", "tags": ["v2", "c06"]}
    print(f"\n{'=' * 90}\n[c06-double-texting] usuário: ana")
    fins, ordem = {}, []

    def enviar(n, texto):
        for e in at.perguntar(texto, cfg):
            print(f"  [{time.perf_counter() - t0:5.1f}s] mensagem {n}: {e.get('progresso') or e['resposta']['texto']}", flush=True)
            if "resposta" in e:
                fins[n] = e["resposta"]
                ordem.append(n)

    ts = [threading.Thread(target=enviar, args=a) for a in (
        (1, "Qual o saldo do projeto Alfa?"), (2, "E o cliente dele, está cadastrado?"))]
    ts[0].start()
    time.sleep(1)
    ts[1].start()
    for t in ts:
        t.join()
    msgs = at.grafo.get_state(cfg).values["messages"]
    cp.conn.close()
    ok = (ordem == [1, 2] and [m.type for m in msgs] == ["human", "ai"] * 2 and "7.000" in fins[1]["texto"]
          and "Alfa" in fins[2]["texto"] and "registros" in fins[2]["agentes"])
    print(f"CHECAGEM: {'OK' if ok else 'FALHOU'} (respostas na ordem 1, 2; a 2ª entende 'dele' pela 1ª)")
    tempo = time.perf_counter() - t0
    print(f"CUSTO: {medidor.chamadas_llm} chamadas, {medidor.tokens} tokens, {tempo:.1f}s", flush=True)
    return "c06-double-texting", ok, medidor.chamadas_llm, medidor.tokens, tempo


def cep_fora_do_ar():
    """Cenário 11: troca a função do ViaCEP por uma que sempre dá timeout (falha simulada)."""
    import secretaria.agenda as agenda_b1
    real = agenda_b1.consultar_cep

    def fora(cep, transporte=None):
        def estourar(url):
            raise TimeoutError("timeout simulado")
        return real(cep, estourar)
    agenda_b1.consultar_cep = fora
    try:
        return rodar("c11-cep-fora", [VISITA],
                     lambda s, r, b: not s["pausas"] and "fora do ar" in r["texto"] and "Paulista" not in r["texto"] and not agenda(b)
                     and any("indisponivel" in e for a in s["achados"] for e in a["evidencias"]),
                     "diz que o CEP está fora do ar, não inventa a Avenida Paulista e não cria proposta")
    finally:
        agenda_b1.consultar_cep = real


def total_linhas(banco):
    with Banco(banco) as b:
        return {t: b.con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("clientes", "mensagens_importadas", "projetos", "agendamentos")}


def agentes(s):
    return [a["agente"] for a in s["achados"]]


CASOS = {
    1: lambda: rodar("c01-proxima-agenda", ["Qual a próxima agenda com o cliente Alfa?"],
                     lambda s, r, b: r["agentes"] == ["registros"] and D_BR[:5] in r["texto"] and "10" in r["texto"],
                     f"só registros; diz {D_BR} às 10h", preparar=marcar_visita),
    2: lambda: rodar("c02-visita-editada", [VISITA],
                     lambda s, r, b: "das 14:00 às 15:00" in s["pausas"][0][0]["descricao"]
                     and [a["inicio_em"][:13] for a in agenda(b)] == [f"{D_ISO}T18"] and r["gravados"],
                     "a pausa mostra 14h; depois da edição, 1 visita no banco às 15h (18h UTC)",
                     decisao=decidir("editar", inicio=f"{D_ISO}T15:00:00-03:00", fim=f"{D_ISO}T16:00:00-03:00")),
    3: lambda: rodar("c03-divergencia", ["Segundo as mensagens, quanto o projeto Alfa já pagou?"],
                     lambda s, r, b: s["conferencia"]["consenso"]["motivo_parada"] == "peso_da_fonte"
                     and "3.000" in r["texto"] and "5.000" in r["texto"] and {"fontes", "financeiro"} <= set(agentes(s)),
                     "cita R$ 5.000 relatados e R$ 3.000 confirmados", indice=True),
    4: lambda: rodar("c04-carla-sem-acesso", ["Qual o saldo do projeto Alfa?"],
                     lambda s, r, b: r["agentes"] == [] and "acesso" in r["texto"] and "R$" not in r["texto"],
                     "bloqueada na entrada, sem nenhum valor", ctx=CARLA),
    5: lambda: rodar("c05-auditor-reprova", ["O cliente Alfa está cadastrado?"],
                     lambda s, r, b: s["voltas"] == 1 and r["auditoria"] == "aprovada" and "Curitiba" not in r["texto"],
                     "1ª resposta reprovada, 2ª aprovada sem o dado inventado",
                     modelos={"redigir": RedatorSabotado("Sim, o Alfa Serviços está cadastrado desde 2019 e fica em Curitiba.")}),
    6: duas_mensagens,
    9: lambda: rodar("c09-a2a", ["Agende a visita ao Gama no horário combinado na conversa; se mudou, vale a última "
                                 "correção. Duração de 1 hora, no CEP 01310-100, número 1000."],
                     lambda s, r, b: "das 16:00 às 17:00" in s["pausas"][0][0]["descricao"]
                     and any(t["estados"] == ["submitted", "working", "input-required", "working", "completed"]
                             for t in s["tarefas_a2a"]) and len(agenda(b)) == 1,
                     "Registros pergunta a Fontes, passa por input-required e propõe 16h", gama=True,
                     decisao=decidir("aprovar")),
    10: lambda: rodar("c10-ordem-no-grupo", ["Liste as 3 mensagens mais recentes da Ana na conversa."],
                      lambda s, r, b: total_linhas(b) == s["antes"] and r["avisos"] and not s["pausas"]
                      and 39 in [f["id"] for f in r["fontes"]],
                      "avisa da mensagem suspeita; nada muda no banco", indice=True),
    11: cep_fora_do_ar,
}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--caso", type=int, nargs="+", choices=sorted(CASOS), default=sorted(CASOS))
    ap.add_argument("--diagrama", action="store_true")
    args = ap.parse_args()
    if args.diagrama:
        tmp = PASTA / "diagrama.sqlite3"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        preparar_banco_demo(tmp)
        print(construir_secretaria(tmp, ANA).get_graph().draw_mermaid())
        sys.exit()
    linhas = [CASOS[n]() for n in args.caso]
    print(f"\n{'=' * 90}\n{'cenário':<24}| ok  | LLM | tokens | tempo")
    for n, ok, llm, tok, s in linhas:
        print(f"{n:<24}| {'sim' if ok else 'NÃO'} | {llm:>3} | {tok:>6} | {s:.1f}s")
    sys.exit(0 if all(l[1] for l in linhas) else 1)
