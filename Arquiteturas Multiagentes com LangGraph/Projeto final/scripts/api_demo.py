"""Usa a API de verdade, por HTTP, com o servidor já rodando (scripts/servidor_api.py).

  python scripts/api_demo.py

1. Ana pergunta o saldo (leitura).
2. Ana pede uma visita: a API devolve "aguardando_decisao" e nada é gravado.
3. Ana manda outra pergunta antes de decidir: a API lembra que há proposta pendente.
4. Ana aprova pela rota /decidir: só agora grava.
5. Carla pede o saldo: bloqueada.
6. Usuário que não existe: a API recusa (422) antes de chegar no grafo.
Também usa o RemoteRunnable do LangServe, que faz a API parecer um Runnable local.
"""
import json
import sys
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8")
URL = "http://127.0.0.1:8000"
SESSAO = "demo-" + datetime.now().strftime("%H%M%S")
DIA = (datetime.now() + timedelta(days=28)).strftime("%d/%m/%Y")


def post(rota, entrada):
    import httpx
    r = httpx.post(f"{URL}/secretaria/{rota}/invoke", json={"input": entrada}, timeout=300)
    return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)


def mostrar(titulo, status, corpo):
    print(f"\n{titulo}\n  HTTP {status}")
    if status != 200:
        print("  ", json.dumps(corpo, ensure_ascii=False)[:300])
        return
    saida = corpo["output"]
    print(f"  situação: {saida['situacao']}")
    for p in saida["progresso"]:
        print(f"    ... {p}")
    if saida["aprovacao"]:
        print(f"  pergunta: {saida['aprovacao']['pergunta']}")
        for p in saida["aprovacao"].get("propostas", []):
            print(f"    - {p['descricao']}")
    if saida["resposta"]:
        print(f"  resposta: {saida['resposta']['texto']}")


def main():
    import httpx
    print("Saúde:", httpx.get(f"{URL}/saude", timeout=10).json())
    ana = {"usuario": "ana", "sessao": SESSAO}
    mostrar("1) Ana: saldo do Alfa", *post("perguntar", {**ana, "pedido": "Qual o saldo do projeto Alfa?"}))
    mostrar("2) Ana: agendar visita", *post("perguntar", {**ana, "pedido":
            f"Agende uma visita presencial ao cliente Alfa em {DIA}, das 14h às 15h, no CEP 01310-100, número 1000."}))
    mostrar("3) Ana: pergunta nova sem decidir", *post("perguntar", {**ana, "pedido": "O cliente Alfa está cadastrado?"}))
    mostrar("4) Ana: aprova", *post("decidir", {**ana, "acao": "aprovar"}))
    mostrar("5) Carla: saldo do Alfa", *post("perguntar", {"usuario": "carla", "sessao": SESSAO,
                                                        "pedido": "Qual o saldo do projeto Alfa?"}))
    mostrar("6) Usuário inexistente", *post("perguntar", {"usuario": "mallory", "pedido": "Qual o saldo?"}))

    from langserve import RemoteRunnable
    remoto = RemoteRunnable(f"{URL}/secretaria/perguntar/")
    saida = remoto.invoke({"usuario": "ana", "sessao": SESSAO + "-rr", "pedido": "Qual a próxima visita com o Alfa?"})
    print(f"\n7) RemoteRunnable (cliente LangServe): {saida['resposta']['texto']}")


if __name__ == "__main__":
    main()
