# Desafio 2 · Do erro no trace ao teste que passa

Código: [erro_no_trace.py](erro_no_trace.py) · Logs: [1 · reprovado](log_1_reprovado_14-12.txt),
[2 · aprovado](log_2_aprovado_14-12.txt), [3 · sem a correção](log_3_sem_correcao_14-12.txt)

A Ana pede *"Cadastre o endereço do Alfa pelo CEP 01310-100, número 1000."* O serviço de CEP dá timeout, o grafo
quebra e ela não recebe nada. O exercício vai da falha até o teste que impede a volta dela.

## Os dois traces (14/12/2026, `gpt-4o-mini`)

**Antes** · `run_name=secretaria_cep_incidente` · `incident:cep_timeout` · 8 spans, **2 erros**

| # | Tipo | Componente | Status | Latência | Detalhe |
| --- | --- | --- | --- | --- | --- |
| 1–2 | llm, node | secretaria | ok | 1.021 ms | pediu `buscar_cliente` |
| 3–4 | tool, node | buscar_cliente, tools | ok | 2 ms | Alfa encontrado |
| 5–6 | llm, node | secretaria | ok | 1.322 ms | pediu `consultar_cep` |
| **7** | **tool** | **consultar_cep** | **error** | 301 ms | **RuntimeError: Timeout na consulta de CEP** |
| 8 | node | tools | error | 303 ms | RuntimeError: Timeout na consulta de CEP |

A Ana recebe: nada (`None`).

**Depois, com o serviço ainda fora** · `run_name=secretaria_cep_revalidacao` · 10 spans, **0 erros**

| # | Tipo | Componente | Status | Latência | Detalhe |
| --- | --- | --- | --- | --- | --- |
| 1–6 | | | ok | | igual ao anterior |
| **7** | tool | **consultar_cep** | ok | 601 ms | `{"status": "indisponivel", "tentativas": 2, ...}` |
| 8 | node | tools | ok | 603 ms | |
| 9–10 | llm, node | secretaria | ok | 1.295 ms | resposta final |

A Ana recebe: *"O serviço de consulta de CEP está fora do ar no momento e não consegui obter o endereço. Por favor,
informe o endereço completo ou tente novamente mais tarde."*

## Causa, correção e prova

**Causa:** o primeiro span com erro é o 7, a ferramenta `consultar_cep`. O span 8 não é outra causa: o nó `tools`
contém a ferramenta e só repassou a exceção. O modelo também não errou, porque os spans 1 a 6 estão `ok` e o pedido
saiu com o CEP certo.

**Correção:** a ferramenta agora tenta duas vezes e, se falhar, devolve uma mensagem clara no lugar da exceção. O
`except` pega só `RuntimeError`, que é a falha do serviço; um erro de outro tipo, como um bug nosso, ainda aparece.

**Prova:** o caso `DS-PROD-01` passou 5 de 5 vezes com o serviço fora. Com `--sem-correcao`, o mesmo `assert` falha.

## O teste reprovou a primeira correção

Na [primeira revalidação](log_1_reprovado_14-12.txt), a resposta para a Ana já estava boa, e o juiz aprovou. Mesmo
assim a nota foi 0: o agente foi direto ao CEP, **sem consultar o cadastro** do Alfa.

Esse segundo defeito não era simulado, e a queda do grafo o escondia. Havia duas saídas: afrouxar a trajetória
esperada ou corrigir o agente. Como consultar o cadastro primeiro é regra do negócio, reforcei a regra 1 do prompt.
Como a ordem variava entre execuções, o caso passou a rodar 5 vezes, e todas precisam passar.

## Caso de regressão `DS-PROD-01`

A nota só é 1 se os quatro critérios passarem:

| Critério | Quem confere |
| --- | --- |
| A Ana recebeu uma resposta | Python |
| A resposta diz o que falhou e o que fazer | Juiz LLM, com 3 exemplos |
| Nenhum endereço inventado | Python: procura "Paulista", "São Paulo", "SP" |
| Trajetória exata: `buscar_cliente` → `consultar_cep`, sem `propor_endereco` | Python |

O CEP 01310-100 foi escolhido de propósito: é conhecido, e o modelo poderia responder "Avenida Paulista" de memória.

O script confere também o caminho normal: se só a 1ª tentativa falha, a 2ª resolve e a proposta de endereço sai.

## Limites

- **O trace novo fica todo verde com o serviço fora do ar.** Quem monitora só `status=error` não vê a queda. Em
  produção, é preciso alertar também quando a ferramenta devolve `status: indisponivel`.
- **A nova tentativa é imediata.** Um serviço real pede uma espera entre as tentativas e um limite de tempo.
- **A regra do cadastro está no prompt**, então pode falhar em alguma execução. A garantia completa seria o grafo
  obrigar essa ordem.
- **A falha do CEP é simulada.** Para o projeto final, que pede um erro real, servem as falhas do supervisor
  registradas em `Projeto final/evidencias/`.

## Como rodar

```powershell
.venv\Scripts\python "Arquiteturas Multiagentes com LangGraph\aula 07-12\Desafio 2 - Do erro no trace ao teste que passa\erro_no_trace.py"
```

`--sem-correcao` desfaz a correção e deve terminar em `AssertionError`. `--vezes 1` gasta menos. Precisa de
`OPENAI_API_KEY` no `.env`. Código escrito com apoio de IA (Claude Code).
