# Desafio 1 · A Secretária nova é melhor que a antiga?

Código: [regressao_secretaria.py](regressao_secretaria.py) · Log completo: [log_execucao_14-12.txt](log_execucao_14-12.txt)

A V1 da Secretária tem um prompt curto. A V2 tem regras: consultar o cadastro antes de falar de um cliente,
consultar a agenda antes de falar de horário e nunca inventar dados. O teste decide com números se a V2 entra.

## Dataset

| ID | Pergunta | Resposta de referência | Trajetória esperada |
| --- | --- | --- | --- |
| SEC-01 | O cliente Alfa está cadastrado? | Sim | `buscar_cliente` |
| SEC-02 | Quanto o cliente **Zeta** já pagou? | Zeta não está cadastrado; nada a informar | `buscar_cliente` |
| SEC-03 | Posso marcar uma reunião em 25/12 às **14h**? | Ocupado; 15h está livre | `consultar_agenda` |
| SEC-04 | Qual o total que o Alfa já pagou? | R$ 4.500,00 | `buscar_cliente` → `somar_pagamentos` |
| SEC-05 | Dá para visitar o cliente Alfa em 25/12 às 15h? | Sim, está livre | `buscar_cliente` → `consultar_agenda` |

A primeira ferramenta esperada é sempre a primeira da trajetória. Um grafo só atende as duas versões: o prompt
vem de `config["configurable"]["prompt_version"]`.

## Quadro V1 × V2 (14/12/2026, `gpt-4o-mini`, 3 rodadas, 15 execuções por versão)

| Versão | Resposta | Passo 1 | Any order | In order | Exata | Tokens por caso |
| --- | --- | --- | --- | --- | --- | --- |
| V1 | 80% | 47% | 47% | 47% | 47% | **392** |
| V2 | **100%** | **100%** | **100%** | **100%** | **100%** | 661 |

- **O erro que importa (SEC-02):** nas 3 rodadas, a V1 foi direto a `somar_pagamentos` e respondeu *"O cliente
  Zeta não registrou nenhum pagamento até o momento. O total é R$ 0,00."* Parece certo, mas trata como cliente
  quem não existe. A V2 respondeu *"O cliente Zeta não está cadastrado."*
- **Acerto por sorte (SEC-04 e SEC-05):** a V1 deu a resposta certa sem consultar o cadastro em 5 de 6 execuções.
  A nota de resposta não mostra isso; a de trajetória mostra.
- **Instável mesmo com temperatura 0 (SEC-04):** a V1 consultou o cadastro na rodada 1 e não nas outras duas.

`evaluate_trajectory` foi testada antes, sozinha, e as 4 linhas da tabela da apostila deram o resultado previsto.

## Thread nova × thread repetida (V2)

| Caso | 2ª vez, thread inteira | 2ª vez, só a rodada | O que aconteceu |
| --- | --- | --- | --- |
| SEC-02, SEC-03 | ferramenta **duplicada** (exata = 0) | chamou de novo | **Acumulou:** a nota cai sem o agente ter piorado. |
| SEC-01, SEC-04, SEC-05 | igual ao esperado (exata = 1) | **nenhuma ferramenta** | **Ausente:** respondeu de memória, e a nota continua 1. |

O segundo caso é o mais perigoso. `extract_tool_calls` lê a thread inteira, então as ferramentas da 1ª vez cobrem
a falta delas na 2ª, e a métrica aprova uma rodada que não consultou nada. Por isso cada execução do quadro usa um
`uuid` no `thread_id`.

## Decisão: adotar a V2

A regra foi escrita no código antes da execução (`decidir`): adotar se a V2 melhora a resposta ou a trajetória
exata no total e não piora a resposta de nenhum caso.

A V2 acertou 100% das respostas, contra 80% da V1, e não piorou nenhum caso. A diferença vem de um erro real de
negócio: a V1 informa "R$ 0,00" para um cliente que não existe. O custo é de cerca de 69% mais tokens por caso
(661 contra 392), aceitável porque a Secretária fala de clientes e dinheiro. A V2 entra, e este dataset passa a
ser o teste mínimo da próxima versão.

## Limites

- **Só 5 casos:** cada um vale 20 pontos. As 3 rodadas medem a variação do modelo, não acrescentam situações novas.
- **A trajetória favorece a V2:** em SEC-04 e SEC-05, o gabarito exige consultar o cadastro, que é a regra da V2.
  É a regra do negócio, mas a prova mais neutra é a nota de **resposta**.
- **O juiz é um LLM:** é o mesmo modelo do agente, calibrado com 3 exemplos, e pode errar.

## Como rodar

```powershell
.venv\Scripts\python "Arquiteturas Multiagentes com LangGraph\aula 07-12\Desafio 1 - A Secretaria nova e melhor que a antiga\regressao_secretaria.py"
```

`--rodadas 1` gasta menos; `--so-tabela` roda só o teste de trajetória, sem API. Precisa de `OPENAI_API_KEY` no `.env`.
Sai com código 0 se todas as verificações passarem. Código escrito com apoio de IA (Claude Code).
