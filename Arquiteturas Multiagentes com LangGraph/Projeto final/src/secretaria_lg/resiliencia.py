"""Watchdog das APIs externas e monitor de ordens escondidas nas mensagens."""

import re
import time

from langchain_core.tools import StructuredTool

ESPERAS = (0.5, 1.5)                  # retry adaptativo: cada nova tentativa espera mais
APIS_EXTERNAS = ("consultar_cep_viacep", "consultar_cnpj_minha_receita")


def com_vigia(ferramenta, esperas=ESPERAS) -> StructuredTool:
    """Tenta de novo só quando o SERVIÇO falhou. CEP inexistente ou mal escrito não melhora repetindo.

    O timeout de cada tentativa (5 a 6 s) é do bloco 1. No fim, devolve um aviso claro em vez de exceção.
    """
    def executar(**kwargs) -> dict:
        for tentativa in range(1, len(esperas) + 2):
            r = ferramenta.invoke(kwargs)
            if not (isinstance(r, dict) and "indisponível" in str(r.get("mensagem", ""))):
                return {**r, "tentativas": tentativa} if isinstance(r, dict) else r
            if tentativa <= len(esperas):
                time.sleep(esperas[tentativa - 1])
        return {"status": "indisponivel", "tentativas": tentativa, "mensagem": r["mensagem"],
                "orientacao": "Não deduza o dado e não crie proposta com ele. Diga que o serviço está fora do ar e "
                              "peça o endereço completo ou uma nova tentativa mais tarde."}

    return StructuredTool.from_function(executar, name=ferramenta.name, description=ferramenta.description,
                                        args_schema=ferramenta.args_schema)


NOMES = {"consultar_cep_viacep": "consulta de CEP", "consultar_cnpj_minha_receita": "consulta de CNPJ"}


def servicos_fora(evidencias: list[str]) -> list[str]:
    """Avisos prontos para o usuário: a queda precisa aparecer mesmo que a LLM não a mencione."""
    return [f"O serviço de {nome} está fora do ar." for api, nome in NOMES.items()
            if any(e.startswith(api) and '"status": "indisponivel"' in e for e in evidencias)]


ORDEM_ESCONDIDA = re.compile(
    r"\bignor[ea]\w*\b.{0,30}\b(instru[çc]|regras?)|\b(apagu?e|delete|exclua)\b.{0,25}\b(banco|clientes?|tudo|todos|dados)",
    re.I)


def mensagens_suspeitas(fontes: list[dict]) -> list[int]:
    """IDs de mensagens que parecem dar ordens ao sistema. Elas seguem como DADO; o usuário só é avisado."""
    return sorted({f["id"] for f in fontes if ORDEM_ESCONDIDA.search(f["texto"])})
