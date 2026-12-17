"""Ponte com o bloco 1: importa o domínio da Secretária IA sem copiar código.

O que NÃO muda no bloco 2 (banco, regras, permissões, as 11 ferramentas e o prompt)
vem de `Agentes Cognitivos com LangChain/Projeto final 2/src/secretaria`.
O que muda (a orquestração em grafo) fica neste pacote.
"""

import sys
from pathlib import Path

RAIZ_PROJETO = Path(__file__).resolve().parents[2]            # .../Projeto final
RAIZ_CURSO = RAIZ_PROJETO.parents[1]                          # .../estudos-engenharia-ia
RAIZ_BLOCO1 = RAIZ_CURSO / "Agentes Cognitivos com LangChain" / "Projeto final 2"
CONVERSA_FICTICIA = RAIZ_BLOCO1 / "dados" / "ficticios" / "conversa_empresa.txt"

if str(RAIZ_BLOCO1 / "src") not in sys.path:
    sys.path.insert(0, str(RAIZ_BLOCO1 / "src"))

from secretaria.agenda import Agenda  # noqa: E402
from secretaria.agente_agenda import (  # noqa: E402
    criar_agente_agenda,
    criar_ferramentas_agenda,
    montar_prompt_agenda,
    obter_chave_api,
)
from secretaria.banco import Banco, Contexto  # noqa: E402

MODELO_PADRAO = "gpt-4o-mini"

__all__ = [
    "Agenda", "Banco", "Contexto", "CONVERSA_FICTICIA", "RAIZ_PROJETO", "RAIZ_BLOCO1",
    "criar_agente_agenda", "criar_ferramentas_agenda", "montar_prompt_agenda",
    "obter_chave_api", "criar_modelo", "preparar_banco_demo",
    "preparar_financeiro_demo", "escrever_conversa_gama",
]


def criar_modelo(temperature: float = 0, modelo: str = MODELO_PADRAO):
    """ChatOpenAI com a mesma configuração do bloco 1 (sem retry automático, timeout 45 s)."""
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=modelo, api_key=obter_chave_api(), temperature=temperature,
                      max_retries=0, timeout=45)


def escrever_conversa_gama(pasta: Path, dia) -> Path:
    """Mensagens fictícias com data FUTURA (a conversa do bloco 1 é de 11/2026 e já passou).

    A segunda corrige a primeira: é a dúvida real que Fontes devolve a Registros no cenário A2A.
    """
    arquivo = Path(pasta) / "conversa_gama.txt"
    arquivo.write_text(
        f"[10/11/2026, 09:00:00] Ana: Visita Gama combinada para {dia:%d/%m/%Y} às 15h, duração de uma hora.\n"
        f"[10/11/2026, 09:05:00] Bruno: Correção: o Gama pediu para a visita de {dia:%d/%m/%Y} às 16h, não mais cedo.\n",
        encoding="utf-8")
    return arquivo


def preparar_banco_demo(caminho: Path, com_indice: bool = False, conversa_extra: Path | None = None) -> int:
    """Mesmo cenário da avaliação do bloco 1: empresa demo, cliente Alfa e conversa fictícia.

    Devolve o id do corpus. `com_indice=True` prepara o índice FAISS e, se houver SUPABASE_DB_URL, também o do
    Supabase (chama a API de embeddings).
    """
    ctx = Contexto("demo", "ana")
    with Banco(caminho) as banco:
        banco.preparar_demo()
        if not Agenda(banco).buscar_cliente(ctx, "Alfa"):
            Agenda(banco).cadastrar_cliente(ctx, "Alfa Serviços", "PF")
        corpus = banco.selecionar_corpus(ctx, "Demonstração fictícia")
        banco.importar(ctx, corpus, CONVERSA_FICTICIA)
        if conversa_extra:
            banco.importar(ctx, corpus, conversa_extra)
            if not Agenda(banco).buscar_cliente(ctx, "Gama"):
                Agenda(banco).cadastrar_cliente(ctx, "Gama Suporte", "PF")
        if com_indice:
            from langchain_openai import OpenAIEmbeddings
            from secretaria.indice_fontes import IndiceFontes, pasta_indice_do_banco
            embeddings = OpenAIEmbeddings(model="text-embedding-3-small", api_key=obter_chave_api(),
                                          max_retries=0, timeout=45)
            IndiceFontes(banco, pasta_indice_do_banco(banco)).preparar(
                ctx, corpus, embeddings, "text-embedding-3-small")
            from .vetores import IndicePGVector, obter_url_supabase
            if url := obter_url_supabase():  # sem a URL, fica só o FAISS local (alternativa sem credenciais)
                try:
                    IndicePGVector(banco, url).preparar(ctx, corpus, embeddings)
                except Exception as erro:  # noqa: BLE001 - a demo segue com o FAISS; a busca avisa a troca
                    print(f"[aviso] Supabase não preparado ({type(erro).__name__}); usando só o índice local.")
    return corpus


def preparar_financeiro_demo(caminho: Path, corpus: int) -> int:
    """Projeto Alfa com R$ 10.000 aceitos, R$ 3.000 CONFIRMADOS e R$ 2.000 só INFORMADOS.

    As mensagens fictícias relatam os dois recebimentos (R$ 5.000). A diferença é proposital:
    é o caso em que a verificação cruzada precisa mudar a resposta. Usa os serviços do bloco 1.
    """
    from secretaria.extracao import analisar_snapshot
    from secretaria.fila_revisao import FilaRevisao
    from secretaria.financeiro import Financeiro
    from secretaria.fixtures_extracao import criar_modelo_fixture
    from secretaria.projetos_fontes import ProjetosFontes

    ctx = Contexto("demo", "ana")
    with Banco(caminho) as banco:
        analise = analisar_snapshot(banco.snapshot_analise(ctx, corpus), criar_modelo_fixture(), "fixture_manual")
        fila = FilaRevisao(banco)
        proposta = fila.registrar_resultado(ctx, analise)["ids"][0]
        fila.decidir(ctx, proposta, 1, "aceitar", "Projeto Alfa conferido.")
        servico = ProjetosFontes(banco)
        versao = servico.prever(ctx, proposta)["versao"]
        projeto = servico.confirmar(ctx, proposta, versao)["projeto_id"]

        fin = Financeiro(banco)
        orcamento = fin.criar_orcamento(ctx, projeto, 1_000_000, 30)["orcamento_id"]
        fin.aceitar_orcamento(ctx, orcamento)
        entrada, restante = fin.definir_parcelas(ctx, orcamento, [
            {"descricao": "Entrada", "valor_centavos": 300_000, "vencimento": "2026-11-09"},
            {"descricao": "Restante", "valor_centavos": 700_000, "vencimento": "2026-11-20"}])["parcelas_ids"]
        pago = fin.informar_pagamento(ctx, entrada, 300_000, "2026-11-09", "demo-entrada")["pagamento_id"]
        fin.confirmar_pagamento(ctx, pago)
        fin.informar_pagamento(ctx, restante, 200_000, "2026-11-09", "demo-segundo")   # fica só "informado"
    return projeto
