"""A v2 · grafo principal do fluxograma (docs/fluxo_secretaria_multiagente.html).

    START → entrada ──(sem rota liberada)──────────────────────────────► resposta → END
               │
               ▼
          supervisor ⇄ especialista (AgentTool)
               │ fila vazia
               ▼
           consenso ──(falta o Financeiro)──► supervisor
               │
               ▼
            redigir → auditor ──(reprovado, até 2 voltas)──► supervisor
                         │ aprovado
                         ├── há proposta ──► aprovacao (interrupt) → gravar → resposta
                         └── só consulta ──► resposta

Diferença para a v1 (equipe.py): lá uma LLM era chamada a cada passo para decidir quem atua, e repetia ou pulava
especialistas. Aqui a LLM escolhe a rota UMA vez, na entrada, e o supervisor executa a fila em Python.
"""

from typing import Annotated, Any, Iterator, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from .a2a import EscolhaHorario, criar_registro, ferramentas_a2a
from .agente_react import recortar_historico
from .auditor import MAX_VOLTAS, MODELO_AUDITOR, Auditoria, auditar
from .base import Banco, criar_modelo
from .consenso import aplicar_consenso
from .entrada import Intencao, Rota, agora_brasilia, interpretar, mascarar, separar_por_permissao
from .equipe import (
    CITACAO, coletar_relatos_no_banco, conferir_recebimentos, reais, relatos_de_recebimento,
    remover_citacoes_sem_fonte)
from .especialistas import criar_agent_tools, evidencias_para_auditoria, mural
from .gravacao import descrever, gravar_propostas, ler_decisao, propostas_pendentes, validar_decisao
from .resiliencia import mensagens_suspeitas, servicos_fora


class RespostaFinal(BaseModel):
    """Saída estruturada do sistema (a API devolve isto)."""
    texto: str
    fontes: list[dict] = Field(default_factory=list, description="Mensagens citadas: id, autor e texto.")
    agentes: list[str] = Field(default_factory=list, description="Especialistas que trabalharam, em ordem.")
    gravados: list[dict] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)
    auditoria: str = "não se aplica"
    precisa_humano: bool = False


class EntradaSecretaria(TypedDict):
    """O que quem usa manda: só a mensagem. O resto do estado é preenchido pelo grafo (e o Studio mostra 1 campo)."""
    messages: Annotated[list[AnyMessage], add_messages]


class EstadoSecretaria(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]   # conversa usuário ↔ Secretária; persiste na thread
    # Daqui para baixo é o estado compartilhado de UM turno: a entrada zera tudo.
    pedido: str
    tipo: str
    fila: list[dict]                  # rotas liberadas que faltam executar
    tarefa: dict | None               # o que o especialista da vez recebeu
    achados: list[dict]
    trilha: list[dict]                # quem chamou quem, e por quê
    tarefas_a2a: list[dict]           # conversas diretas entre especialistas, com os estados
    avisos: list[str]
    bloqueadas: list[dict]
    conferencia: dict | None
    rascunho: str
    auditoria: dict | None
    voltas: int
    decisao: dict | None
    gravados: list[dict]
    resposta: dict | None


def _avisar(texto: str) -> None:
    get_stream_writer()({"progresso": texto})


def _rota(agente: str) -> Rota:
    return Rota(agente=agente, acao="consultar", instrucao="")


PROMPT_REDIGIR = """Você é a Secretária. Responda ao usuário em português claro e curto, só com os achados abaixo.
- Mensagens da conversa que você pode citar: {ids}. Cite o código entre parênteses logo depois do fato que veio dela.
  Código de mensagem não é número de proposta nem de cliente.
- Proposta está PENDENTE: descreva o que será gravado e diga que falta a aprovação do usuário. Nunca diga que já está
  agendada ou cadastrada.
- Se houver CONFERÊNCIA, ela prevalece sobre os achados, e os dois valores precisam aparecer.
- Se os achados não respondem, diga o que falta. Não invente. Valores só em reais."""

SEM_ACESSO = {"agente": "financeiro", "fontes": [], "dados": {"acesso_negado": True}}


def construir_secretaria(caminho_banco, ctx, modelo=None, checkpointer=None, modelos: dict | None = None,
                         roteador=None, juiz=None, ferramentas=None, interprete=None):
    """`modelos`, `roteador`, `juiz`, `interprete` e `ferramentas` existem para o modo sem chave."""
    modelos = modelos or {}
    if modelo is None and not (roteador and juiz and modelos):
        modelo = criar_modelo()
    roteador = roteador or modelo.with_structured_output(Intencao)
    juiz = juiz or criar_modelo(modelo=MODELO_AUDITOR).with_structured_output(Auditoria)
    redator = modelos.get("redigir") or modelo
    registro = criar_registro(caminho_banco, ctx, interprete or (
        modelo.with_structured_output(EscolhaHorario) if modelo else None))
    agent_tools = criar_agent_tools(caminho_banco, ctx, modelo, modelos, ferramentas,
                                    extras={"registros": ferramentas_a2a(registro)})
    with Banco(caminho_banco) as banco:
        perfil = banco._usuario(ctx)["perfil"]

    def pode(agente: str) -> bool:
        return bool(separar_por_permissao(perfil, [_rota(agente)])[0])

    # ---------- nós ----------
    def entrada(state: EstadoSecretaria) -> dict:
        ultima = state["messages"][-1]
        # O chat do LangGraph Studio manda o conteúdo em blocos ([{"type": "text", "text": ...}]), não como texto puro.
        pedido = mascarar(ultima.text if isinstance(ultima.content, list) else ultima.content)
        limpa = HumanMessage(content=pedido, id=ultima.id)            # mesmo id: substitui a original no histórico
        intencao = interpretar(roteador, [*state["messages"][:-1], limpa], ctx.usuario_id)
        rotas = intencao.rotas if intencao.tipo == "pedido" else []
        liberadas, bloqueadas = separar_por_permissao(perfil, rotas)
        _avisar("Pedido entendido: " + (" → ".join(r["agente"] for r in liberadas) or intencao.tipo))
        return {
            "messages": [limpa], "pedido": pedido, "tipo": intencao.tipo, "fila": liberadas, "tarefa": None,
            "achados": [], "conferencia": None, "rascunho": "", "auditoria": None, "voltas": 0, "decisao": None,
            "gravados": [], "resposta": None, "bloqueadas": bloqueadas, "tarefas_a2a": [],
            "trilha": [{"de": "entrada", "para": r["agente"], "motivo": intencao.motivo} for r in liberadas],
            "avisos": [f"Seu perfil ({perfil}) não tem acesso a: {b['agente']} ({b['acao']})." for b in bloqueadas]}

    def supervisor(state: EstadoSecretaria) -> dict:
        """Python: tira a próxima tarefa da fila. Não executa nada da área de ninguém."""
        if not state["fila"]:
            return {"tarefa": None}
        tarefa, *resto = state["fila"]
        return {"tarefa": tarefa, "fila": resto}

    def especialista(state: EstadoSecretaria) -> dict:
        tarefa = state["tarefa"]
        nome = tarefa["agente"]
        _avisar(f"{nome.capitalize()} trabalhando...")
        # Numa correção pedida pelo auditor, o achado novo substitui o reprovado.
        anteriores = [a for a in state["achados"] if not (a["agente"] == nome and tarefa.get("refazer"))]
        achado = agent_tools[nome].invoke({"instrucao": tarefa["instrucao"], "pedido": state["pedido"],
                                           "mural": mural(anteriores)})
        avisos = [achado["texto"]] if achado["status"] == "indisponivel" else []
        avisos += servicos_fora(achado["evidencias"])
        avisos += [f"A M{i:04d} parece dar ordens ao sistema; foi tratada só como texto."
                   for i in mensagens_suspeitas(achado["fontes"])]
        return {"achados": [*anteriores, achado], "tarefas_a2a": state["tarefas_a2a"] + registro.recolher(),
                "avisos": state["avisos"] + [a for a in avisos if a not in state["avisos"]]}

    def consenso(state: EstadoSecretaria) -> dict:
        """Cruza o que foi DITO com o que está CONFIRMADO. Se falta um lado, busca antes de decidir."""
        pedido, achados, trilha = state["pedido"], state["achados"], state["trilha"]
        barreira = [] if pode("financeiro") else [SEM_ACESSO]
        ja_pediu = tuple(t["para"] for t in trilha if t["de"] == "consenso")
        r = conferir_recebimentos(pedido, achados + barreira, ja_pediu)
        if r and r.get("falta") == "coletar_relatos":
            _avisar("Conferindo os relatos de pagamento da conversa...")
            achados = [*achados, {**coletar_relatos_no_banco(caminho_banco, ctx), "status": "ok", "evidencias": []}]
            trilha = [*trilha, {"de": "consenso", "para": "coletar_relatos",
                                "motivo": "Pagamento citado na conversa: preciso de todos os relatos."}]
            r = conferir_recebimentos(pedido, achados + barreira, (*ja_pediu, "coletar_relatos"))
        saida = {"achados": achados, "trilha": trilha, "conferencia": None}
        if r and r.get("falta") == "financeiro":
            trechos = " | ".join(x["texto"] for x in relatos_de_recebimento(achados))
            tarefa = {"agente": "financeiro", "acao": "consultar", "instrucao":
                      f"Informe o recebido confirmado e o saldo do projeto citado nestes relatos: {trechos}"}
            trilha = [*trilha, {"de": "consenso", "para": "financeiro",
                                "motivo": "Há relato de recebimento sem conferência no banco."}]
            return {**saida, "fila": [tarefa], "trilha": trilha}
        return {**saida, "conferencia": aplicar_consenso(r) if r else None}

    def redigir(state: EstadoSecretaria) -> dict:
        _avisar("Escrevendo a resposta...")
        conf, parecer = state["conferencia"], state["auditoria"]
        ids = {f["id"] for a in state["achados"] for f in a["fontes"]}
        quadro = (f"Agora: {agora_brasilia()} (Brasília).\nPEDIDO: {state['pedido']}\n\n"
                  f"ACHADOS:\n{mural(state['achados'])}")
        for p in propostas_pendentes(state["achados"]):
            quadro += f"\n\nPROPOSTA PENDENTE nº {p['proposta_id']}: {descrever(p)}."
        if state["avisos"]:
            quadro += f"\n\nAVISOS QUE O USUÁRIO PRECISA SABER: {' '.join(state['avisos'])}"
        if conf:
            quadro += f"\n\nCONFERÊNCIA ({conf['status']}): {conf['nota']}"
        if parecer:
            quadro += f"\n\nA RESPOSTA ANTERIOR FOI REPROVADA: {parecer['orientacao']}\nAnterior: {state['rascunho']}"
        prompt = PROMPT_REDIGIR.format(ids=", ".join(f"M{i:04d}" for i in sorted(ids)) or "nenhuma (não cite)")
        texto = redator.invoke([SystemMessage(prompt), *recortar_historico(state["messages"]),
                                SystemMessage(quadro)]).content
        texto = remover_citacoes_sem_fonte(texto, ids)
        # Garantia em Python: a divergência chega ao usuário mesmo que a LLM a omita.
        if conf and conf["status"] != "confere" and conf["nota"] not in texto:
            valores = [reais(conf[c]).removesuffix(",00") for c in ("relatado_centavos", "confirmado_centavos")
                       if conf.get(c) is not None]
            if conf["status"] != "divergente" or not all(v in texto for v in valores):
                texto += f"\n\n**Conferência:** {conf['nota']}"
        # A fonte também não depende da redação: se ela sumiu, entram as que os agentes de fato usaram.
        usadas = {*(conf["fontes"] if conf else []),
                  *(t["result"]["mensagem_id"] for t in state["tarefas_a2a"] if t["status"] == "completed"),
                  *(int(i) for a in state["achados"] for i in CITACAO.findall(a["texto"]))} & ids
        if usadas and not CITACAO.search(texto):
            texto += f" (fonte: {', '.join(f'M{i:04d}' for i in sorted(usadas))})"
        for aviso in state["avisos"]:
            if aviso.endswith("fora do ar.") and "fora do ar" not in texto:
                texto = f"{aviso} {texto}"
        return {"rascunho": texto}

    def auditor(state: EstadoSecretaria) -> dict:
        _avisar("Auditando a resposta...")
        conf, achados = state["conferencia"], state["achados"]
        evidencias = evidencias_para_auditoria(achados) + (f"\n[consenso] {conf['nota']}" if conf else "")
        evidencias += "".join(f"\n[proposta pendente nº {p['proposta_id']}] {descrever(p)}"
                              for p in propostas_pendentes(achados))
        parecer = auditar(juiz, state["pedido"], state["rascunho"], evidencias,
                          {f["id"] for a in achados for f in a["fontes"]},
                          propostas_pendentes(achados), state["avisos"],
                          ditos=" ".join([state["pedido"], *(f["texto"] for a in achados for f in a["fontes"])]))
        refazer = not parecer.aprovado and state["voltas"] < MAX_VOLTAS
        saida: dict[str, Any] = {"auditoria": {**parecer.model_dump(), "aprovado": parecer.aprovado,
                                               "refazer": refazer}}
        if refazer:
            culpado = parecer.quem_corrige
            saida["voltas"] = state["voltas"] + 1
            saida["trilha"] = [*state["trilha"], {"de": "auditor", "para": culpado,
                                                  "motivo": f"{parecer.problema}: {parecer.orientacao}"}]
            if culpado in agent_tools and pode(culpado):
                saida["fila"] = [{"agente": culpado, "acao": "consultar", "refazer": True,
                                  "instrucao": f"{parecer.orientacao} (correção pedida pelo auditor)"}]
        return saida

    def aprovacao(state: EstadoSecretaria) -> dict:
        """interrupt → a pessoa decide → resume. Nada antes do interrupt pode gravar: o nó roda de novo na volta."""
        propostas = propostas_pendentes(state["achados"])
        decisao = interrupt({
            "pergunta": "Posso gravar?", "resposta": state["rascunho"],
            "propostas": [{"tipo": p["tipo"], "proposta_id": p["proposta_id"], "descricao": descrever(p)}
                          for p in propostas],
            "opcoes": ["aprovar", "rejeitar", "editar (inicio e fim em ISO, -03:00)"]})
        decisao = ler_decisao(decisao)
        acao, aviso = validar_decisao(decisao, ctx.usuario_id)
        return {"decisao": {**(decisao if isinstance(decisao, dict) else {}), "acao": acao},
                "avisos": state["avisos"] + ([aviso] if aviso else [])}

    def gravar(state: EstadoSecretaria) -> dict:
        if state["decisao"]["acao"] == "rejeitar":
            return {"gravados": []}
        gravados, avisos = gravar_propostas(caminho_banco, ctx, propostas_pendentes(state["achados"]),
                                            state["decisao"])
        return {"gravados": gravados, "avisos": state["avisos"] + avisos}

    def resposta(state: EstadoSecretaria) -> dict:
        parecer, decisao, conf = state["auditoria"], state["decisao"], state["conferencia"]
        reprovada = bool(parecer and not parecer["aprovado"])
        if state["tipo"] == "bloquear":
            texto = "Não posso atender a esse pedido. Posso consultar mensagens, agenda, clientes e projetos."
        elif reprovada:
            texto = ("Não consegui confirmar essa resposta com segurança, então prefiro não afirmar. "
                     f"O que faltou: {parecer['orientacao']}")
        elif decisao:
            texto = " ".join(f"Gravado: {g['descricao']}." for g in state["gravados"]) or "Nada foi gravado."
            texto = " ".join([texto, *state["avisos"]])
        else:
            texto = state["rascunho"] or " ".join(state["avisos"])     # sem rascunho: o Router bloqueou tudo
        citadas = {int(i) for i in CITACAO.findall(texto)}
        fontes = {f["id"]: f for a in state["achados"] for f in a["fontes"] if f["id"] in citadas}
        final = RespostaFinal(
            texto=texto, fontes=list(fontes.values()), gravados=state["gravados"], avisos=state["avisos"],
            agentes=list(dict.fromkeys(a["agente"] for a in state["achados"])),
            auditoria="não se aplica" if not parecer else "reprovada" if reprovada else "aprovada",
            precisa_humano=reprovada or bool(conf and (conf.get("consenso") or {}).get("precisa_humano")))
        return {"resposta": final.model_dump(), "messages": [AIMessage(content=texto, name="secretaria")]}

    # ---------- arestas ----------
    def depois_da_entrada(s: EstadoSecretaria) -> str:
        if s["fila"]:
            return "supervisor"
        return "resposta" if s["tipo"] == "bloquear" or s["bloqueadas"] else "redigir"

    def depois_do_auditor(s: EstadoSecretaria) -> str:
        if s["auditoria"]["refazer"]:
            return "supervisor"
        return "aprovacao" if s["auditoria"]["aprovado"] and propostas_pendentes(s["achados"]) else "resposta"

    b = StateGraph(EstadoSecretaria, input_schema=EntradaSecretaria)
    for no in (entrada, supervisor, especialista, consenso, redigir, auditor, aprovacao, gravar, resposta):
        b.add_node(no.__name__, no)
    b.add_edge(START, "entrada")
    b.add_conditional_edges("entrada", depois_da_entrada, ["supervisor", "redigir", "resposta"])
    b.add_conditional_edges("supervisor", lambda s: "especialista" if s["tarefa"] else "consenso",
                            ["especialista", "consenso"])
    b.add_edge("especialista", "supervisor")
    b.add_conditional_edges("consenso", lambda s: "supervisor" if s["fila"] else "redigir", ["supervisor", "redigir"])
    # Conversa sem dados (ex.: "bom dia") não tem evidência para auditar.
    b.add_conditional_edges("redigir", lambda s: "auditor" if s["achados"] else "resposta", ["auditor", "resposta"])
    b.add_conditional_edges("auditor", depois_do_auditor, ["supervisor", "aprovacao", "resposta"])
    b.add_edge("aprovacao", "gravar")
    b.add_edge("gravar", "resposta")
    b.add_edge("resposta", END)
    return b.compile(checkpointer=checkpointer, name="secretaria")


# ---------- uso ----------
def entrada_do_usuario(texto: str) -> dict:
    """Mascara ANTES do invoke: assim o dado pessoal não entra nem no primeiro checkpoint nem no trace."""
    return {"messages": [HumanMessage(mascarar(texto))]}


def decidir(acao: str, **campos) -> Command:
    """decidir("aprovar") · decidir("rejeitar") · decidir("editar", inicio=..., fim=...)"""
    return Command(resume={"acao": acao, **campos})


def transmitir(grafo, entrada_ou_decisao, config: dict) -> Iterator[dict]:
    """Streaming do fluxo: {"progresso"} a cada passo e, no fim, {"aprovacao"} ou {"resposta"}."""
    for modo, dado in grafo.stream(entrada_ou_decisao, config, stream_mode=["custom", "updates"]):
        if modo == "custom":
            yield dado
        elif "__interrupt__" in dado:
            yield {"aprovacao": dado["__interrupt__"][0].value}
        elif "resposta" in dado:
            yield {"resposta": dado["resposta"]["resposta"]}
