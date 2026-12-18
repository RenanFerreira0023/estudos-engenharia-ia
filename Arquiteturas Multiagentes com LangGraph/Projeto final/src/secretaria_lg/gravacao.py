"""Caixas "Aprovação humana" e "Gravar". A única escrita do sistema passa por aqui, com os serviços do bloco 1."""

import json
from datetime import datetime

from .base import Agenda, Banco


def propostas_pendentes(achados: list[dict]) -> list[dict]:
    """Uma por (tipo, id): repetir a delegação devolve a mesma proposta, que não pode virar duas aprovações."""
    unicas = {(p["tipo"], p["proposta_id"]): p for a in achados for p in a["dados"].get("propostas", [])
              if p.get("estado") == "pendente"}
    return sorted(unicas.values(), key=lambda p: p["tipo"])            # cadastro_cliente antes de visita


def descrever(p: dict) -> str:
    if p["tipo"] == "visita":
        i, f, e = datetime.fromisoformat(p["inicio"]), datetime.fromisoformat(p["fim"]), p["endereco"]
        return (f"visita a {p['cliente']} em {i:%d/%m/%Y}, das {i:%H:%M} às {f:%H:%M}, com {p['atendente']}, em "
                f"{e['logradouro']}, {e['numero']}, {e['cidade']}/{e['uf']}")
    return f"cadastro de {p['razao_social']} (CNPJ {p['cnpj']})"


def ler_decisao(valor):
    """O Studio pode devolver a decisão como TEXTO com JSON dentro. Só converte se for um JSON de objeto; o resto
    segue como veio e cai em "decisão inválida" no validar_decisao."""
    if isinstance(valor, str):
        try:
            convertido = json.loads(valor)
        except ValueError:
            return valor
        return convertido if isinstance(convertido, dict) else valor
    return valor


def validar_decisao(decisao, usuario: str) -> tuple[str, str]:
    """(ação, aviso). Qualquer coisa fora do contrato vira rejeição: na dúvida, nada é gravado."""
    if not isinstance(decisao, dict) or decisao.get("acao") not in ("aprovar", "editar", "rejeitar"):
        return "rejeitar", "Decisão inválida: nada foi gravado."
    if decisao.get("usuario", usuario) != usuario:                     # authorize
        return "rejeitar", "Só quem fez o pedido pode aprovar: nada foi gravado."
    if decisao["acao"] == "editar" and not (decisao.get("inicio") and decisao.get("fim")):
        return "rejeitar", "Edição sem novo início e fim: nada foi gravado."
    return decisao["acao"], ""


def _editar_visita(banco, ctx, proposta_id: int, inicio: str, fim: str) -> dict:
    """Editar = nova proposta com o horário trocado. Passa de novo por todas as regras (conflito, data futura)."""
    linha = banco.con.execute("SELECT cliente_id, atendente_id, endereco_json FROM propostas_visita "
                              "WHERE empresa_id=? AND id=? AND solicitante_id=?",
                              (ctx.empresa_id, proposta_id, ctx.usuario_id)).fetchone()
    if linha is None:
        raise PermissionError("Proposta não pertence ao usuário atual.")
    return {"tipo": "visita", **Agenda(banco).propor_visita(
        ctx, linha["cliente_id"], inicio, fim, json.loads(linha["endereco_json"]), linha["atendente_id"])}


def gravar_propostas(caminho_banco, ctx, propostas: list[dict], decisao: dict) -> tuple[list[dict], list[str]]:
    """(gravados, avisos). Confirmar duas vezes devolve o mesmo registro: os serviços do bloco 1 são idempotentes."""
    gravados, avisos = [], []
    with Banco(caminho_banco) as banco:
        agenda = Agenda(banco)
        for p in propostas:
            if p["tipo"] == "visita" and decisao["acao"] == "editar":
                # Se a edição for recusada (conflito, data passada), o aviso precisa citar o horário EDITADO,
                # não o original: achado ao repetir a edição no LangGraph Studio (17/12).
                p = {**p, "inicio": decisao["inicio"], "fim": decisao["fim"]}
            try:
                if p["tipo"] == "visita":
                    if decisao["acao"] == "editar":
                        p = _editar_visita(banco, ctx, p["proposta_id"], decisao["inicio"], decisao["fim"])
                    r = agenda.confirmar_visita(ctx, p["proposta_id"])
                else:
                    r = agenda.confirmar_cadastro_cliente(ctx, p["proposta_id"])
            except (ValueError, PermissionError) as erro:
                avisos.append(f"Não gravei {descrever(p)}: {erro}")
                continue
            if r["estado"] == "conflito":
                avisos.append(f"Não gravei {descrever(p)}: {r['aviso']}")
            else:
                gravados.append({"tipo": p["tipo"], "descricao": descrever(p), **r})
    return gravados, avisos
