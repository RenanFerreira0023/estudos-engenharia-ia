"""Caixa "Consenso": quando Fontes e Financeiro dão números diferentes, o peso da FONTE decide, em Python.

| Origem     | Peso | Por quê                                                                |
|------------|------|------------------------------------------------------------------------|
| financeiro | 0,8  | Pagamento confirmado por uma pessoa, com auditoria no banco            |
| conversa   | 0,2  | Relato no grupo: pode ser promessa, engano ou repetição                |

Um valor só vence se o seu peso chegar a 0,6. A conversa sozinha (0,2) nunca vence: vai para uma pessoa.
"""

from .equipe import reais

PESOS = {"financeiro": 0.8, "conversa": 0.2}
LIMIAR = 0.6


def ponderar(votos: list[dict]) -> dict:
    """votos = [{"origem", "centavos"}]. Devolve o valor, a confiança e o motivo da parada."""
    por_valor: dict[int, float] = {}
    for v in votos:
        por_valor[v["centavos"]] = por_valor.get(v["centavos"], 0) + PESOS[v["origem"]]
    if not por_valor:
        return {"valor_centavos": None, "confianca": 0.0, "motivo_parada": "sem_votos", "precisa_humano": True}
    valor, peso = max(por_valor.items(), key=lambda item: item[1])
    confianca = round(peso, 2)
    if confianca < LIMIAR:
        return {"valor_centavos": None, "confianca": confianca, "motivo_parada": "sem_acordo", "precisa_humano": True}
    motivo = "convergiu" if len(por_valor) == 1 else "peso_da_fonte"
    return {"valor_centavos": valor, "confianca": confianca, "motivo_parada": motivo, "precisa_humano": False}


def aplicar_consenso(conferencia: dict) -> dict:
    """Acrescenta votos, pesos e decisão ao resultado da conferência da v1."""
    relatado, confirmado = conferencia.get("relatado_centavos"), conferencia.get("confirmado_centavos")
    if relatado is None and confirmado is None:
        return {**conferencia, "consenso": None}             # sem_acesso ou sem_registro: não há dois números
    votos = [{"origem": "conversa", "centavos": relatado}] if relatado is not None else []
    if confirmado is not None:
        votos.append({"origem": "financeiro", "centavos": confirmado})
    decisao = ponderar(votos)
    nota = conferencia["nota"]
    if decisao["precisa_humano"]:
        nota += " Sem registro confirmado, uma pessoa precisa conferir."
    elif decisao["motivo_parada"] == "peso_da_fonte":
        nota += f" Vale {reais(decisao['valor_centavos'])}: pagamento confirmado pesa mais que relato."
    return {**conferencia, "nota": nota, "consenso": {**decisao, "votos": votos, "pesos": PESOS}}
