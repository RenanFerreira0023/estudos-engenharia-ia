"""Caixas dos três subgrafos: cada especialista ReAct encapsulado como AgentTool.

AgentTool = um agente inteiro atrás de uma ferramenta com contrato fixo. Quem chama não vê as mensagens internas,
só o que entra (instrução, pedido, mural) e o que sai (Achado). Se o especialista falha, o contrato continua valendo:
volta um achado "indisponivel", e o grafo principal segue e avisa o usuário.
"""

import json
from datetime import datetime
from typing import Literal

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool, tool
from pydantic import BaseModel, Field

from .agente_react import construir_agente_react
from .base import Agenda, Banco, criar_ferramentas_agenda
from .entrada import FUSO, agora_brasilia
from .equipe import FERRAMENTAS_POR_ESPECIALISTA, PROMPTS, REGRAS_COMUNS, montar_achado
from .resiliencia import APIS_EXTERNAS, com_vigia

TENTATIVAS_AGENTE = 2
DESCRICOES = {
    "fontes": "Localiza, conta e cita mensagens da conversa importada.",
    "registros": "Consulta clientes, agenda, CEP e CNPJ e cria propostas pendentes.",
    "financeiro": "Consulta orçamento aceito, pagamentos confirmados e saldo no banco.",
}
PROMPT_FONTES = (
    "Você é o especialista em FONTES: localiza o que foi dito na conversa importada. Para listar ou contar por autor, "
    "palavra ou data, use consultar_mensagens; todas as palavras de `termos` precisam estar na mesma mensagem, então "
    "use uma ou duas e, se vier zero, tente com menos. Para uma pergunta aberta, em que você não sabe a palavra exata, "
    "use listar_corpora_acessiveis e depois buscar_mensagens_fonte (traz só os 3 trechos mais próximos). "
    "Transcreva e cite cada fato com o ID no formato M0004. Se uma mensagem posterior corrige outra, aponte a mais "
    "recente. Relato de pagamento é 'informado na conversa', nunca 'recebido'.")
PROMPT_EXTRA = {"registros": (
    " Para saber as visitas já marcadas com um cliente, use consultar_visitas_do_cliente. Os horários do pedido já são "
    "de Brasília: 14h vira T14:00:00-03:00. Nunca some nem subtraia 3 horas. Se o pedido diz que o "
    "horário está na conversa, use perguntar_horario_combinado; se voltar uma pergunta que o pedido já responde, use "
    "responder_colega. Se consultar_cep_viacep vier indisponivel, não crie a proposta.")}


class ContratoEspecialista(BaseModel):
    instrucao: str = Field(description="O que o especialista deve fazer.")
    pedido: str = Field(description="Pedido original do usuário.")
    mural: str = Field(default="(nenhum achado ainda)", description="Conclusões dos colegas.")


def ferramenta_visitas(caminho_banco, ctx):
    @tool
    def consultar_visitas_do_cliente(cliente: str) -> dict:
        """Lista as visitas confirmadas do usuário atual com um cliente, em ordem de data (horário de Brasília)."""
        with Banco(caminho_banco) as banco:
            visitas = [{**v, **{c: f"{datetime.fromisoformat(v[c]).astimezone(FUSO):%d/%m/%Y %H:%M}"
                                for c in ("inicio_em", "fim_em")}}
                       for v in Agenda(banco).listar_agenda(ctx) if cliente.strip().lower() in v["cliente"].lower()]
        return {"status": "ok" if visitas else "nenhuma_visita", "visitas": visitas}
    return consultar_visitas_do_cliente


def ferramenta_mensagens(caminho_banco, ctx):
    """Substitui consultar_mensagens_estruturado na v2.

    A original recebe uma frase e usa OUTRA LLM para montar o plano. Essa segunda interpretação trocou lista por
    contagem ou acrescentou termos em várias rodadas. Aqui o próprio especialista preenche os filtros, e o SQL fixo e
    a checagem de acesso continuam sendo os do bloco 1.
    """
    from secretaria.consulta_estruturada import PlanoConsultaMensagens, executar_plano
    from secretaria.indice_fontes import corpora_acessiveis

    @tool
    def consultar_mensagens(operacao: Literal["listar", "contar"], termos: list[str] | None = None, autor: str = "",
                            inicio: str = "", fim_exclusivo: str = "", mais_recentes_primeiro: bool = True,
                            limite: int = 20) -> dict:
        """Lista ou conta mensagens por palavras, autor (primeiro nome) e período (AAAA-MM-DD). Filtros são opcionais."""
        try:
            plano = PlanoConsultaMensagens(
                tipo="lista" if operacao == "listar" else "contagem", termos=termos or [], autor=autor or None,
                data_inicio_local=inicio or None, data_fim_local_exclusiva=fim_exclusivo or None, limite=limite,
                ordem="recente" if mais_recentes_primeiro else "cronologica")
        except ValueError as erro:
            return {"status": "filtro_invalido", "mensagem": str(erro)[:300]}
        with Banco(caminho_banco) as banco:
            partes = [executar_plano(banco, ctx, c["id"], plano) for c in corpora_acessiveis(banco, ctx)]
        if not partes:
            return {"status": "sem_conversa_acessivel", "mensagem": "Este usuário não tem conversa importada."}
        if operacao == "contar":
            return {"status": "ok", "total": sum(p["total"] for p in partes)}
        return {"status": "ok", "mensagens": [
            {k: m[k] for k in ("id", "data_original", "autor", "texto")} for p in partes for m in p["mensagens"]][:limite]}
    return consultar_mensagens


def _evidencias(mensagens) -> list[str]:
    """Retornos das ferramentas, encurtados: é contra isto que o auditor confere a resposta."""
    return [f"{m.name}: {str(m.content)[:1500]}" for m in mensagens if isinstance(m, ToolMessage)]


def criar_agent_tools(caminho_banco, ctx, modelo, modelos: dict | None = None, ferramentas=None,
                      extras: dict | None = None) -> dict[str, StructuredTool]:
    """Um AgentTool por especialista. `extras` acrescenta ferramentas por nome de especialista."""
    modelos = modelos or {}
    caixa = {f.name: com_vigia(f) if f.name in APIS_EXTERNAS else f
             for f in (ferramentas or criar_ferramentas_agenda(caminho_banco, ctx))}
    proprias = {n: [caixa[f] for f in fs] for n, fs in FERRAMENTAS_POR_ESPECIALISTA.items()}
    proprias["registros"].append(ferramenta_visitas(caminho_banco, ctx))
    proprias["fontes"] = [f for f in proprias["fontes"] if f.name != "consultar_mensagens_estruturado"]
    proprias["fontes"].append(ferramenta_mensagens(caminho_banco, ctx))
    if ferramentas is None:  # modo real: a busca semântica passa a usar o Supabase (FAISS local se não houver)
        from .vetores import ferramenta_busca_fontes
        proprias["fontes"] = [f for f in proprias["fontes"] if f.name != "buscar_mensagens_fonte"]
        proprias["fontes"].append(ferramenta_busca_fontes(caminho_banco, ctx))
    for nome, lista in (extras or {}).items():
        proprias[nome].extend(lista)

    def criar(nome: str) -> StructuredTool:
        subgrafo = construir_agente_react(
            caminho_banco, ctx, modelo=modelos.get(nome) or modelo, nome=nome, ferramentas=proprias[nome],
            prompt=REGRAS_COMUNS.format(usuario=ctx.usuario_id, agora=agora_brasilia())
            + (PROMPT_FONTES if nome == "fontes" else PROMPTS[nome]) + PROMPT_EXTRA.get(nome, ""))

        def executar(instrucao: str, pedido: str, mural: str = "(nenhum achado ainda)") -> dict:
            tarefa = f"INSTRUÇÃO: {instrucao}\n\nPEDIDO ORIGINAL: {pedido}\n\nACHADOS DOS COLEGAS:\n{mural}"
            erro = ""
            for _ in range(TENTATIVAS_AGENTE):
                try:
                    msgs = subgrafo.invoke({"messages": [HumanMessage(tarefa)]}, {"recursion_limit": 24})["messages"]
                    return {**montar_achado(nome, instrucao, msgs), "status": "ok", "evidencias": _evidencias(msgs)}
                except Exception as exc:  # noqa: BLE001 - fronteira do contrato: o erro vira dado, com o tipo à vista
                    erro = f"{type(exc).__name__}: {str(exc)[:200]}"
            return {"agente": nome, "instrucao": instrucao, "texto": f"O especialista {nome} não respondeu.",
                    "ferramentas": [], "fontes": [], "dados": {}, "status": "indisponivel", "evidencias": [erro]}

        return StructuredTool.from_function(executar, name=f"agente_{nome}", description=DESCRICOES[nome],
                                            args_schema=ContratoEspecialista)

    return {nome: criar(nome) for nome in FERRAMENTAS_POR_ESPECIALISTA}


def mural(achados: list[dict]) -> str:
    return "\n".join(f"[{a['agente']}] {a['texto']}" for a in achados) or "(nenhum achado ainda)"


def evidencias_para_auditoria(achados: list[dict]) -> str:
    linhas = []
    for a in achados:
        linhas += [f"[{a['agente']}] {e}" for e in a.get("evidencias", [])]
        linhas += [f"[{a['agente']}] M{f['id']:04d} {f['autor']}: {f['texto']}" for f in a["fontes"]]
    return "\n".join(linhas) or "(nenhuma ferramenta foi usada)"


def como_json(valor) -> str:
    return json.dumps(valor, ensure_ascii=False, default=str)
