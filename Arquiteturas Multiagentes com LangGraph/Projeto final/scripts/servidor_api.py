"""Sobe a API da Secretária (LangServe) em http://localhost:8000.

  python scripts/servidor_api.py
  Playground:  http://localhost:8000/secretaria/perguntar/playground/
  Documentação: http://localhost:8000/docs

Exemplo (PowerShell):
  Invoke-RestMethod -Method Post -Uri http://localhost:8000/secretaria/perguntar/invoke -ContentType "application/json" `
    -Body '{"input": {"usuario": "ana", "sessao": "s1", "pedido": "Qual o saldo do projeto Alfa?"}}'
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import uvicorn  # noqa: E402

from secretaria_lg.api import criar_app  # noqa: E402
from secretaria_lg.observabilidade import ligar_langsmith  # noqa: E402

if __name__ == "__main__":
    projeto = ligar_langsmith()
    print(f"LangSmith: {'projeto ' + projeto if projeto else 'desligado (sem chave)'}")
    uvicorn.run(criar_app(RAIZ / "execucao" / "api"), host="127.0.0.1", port=8000)
