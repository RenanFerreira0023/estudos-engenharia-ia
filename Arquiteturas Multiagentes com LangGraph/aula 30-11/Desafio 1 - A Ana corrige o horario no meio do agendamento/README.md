# Desafio 1 · A Ana corrige o horário no meio do agendamento

Código: [double_text_agenda.py](double_text_agenda.py) · Log completo: [log_execucao_04-12.txt](log_execucao_04-12.txt)

A Ana escreve *"agende a visita ao cliente Alfa dia 25 às 14h"* e, 0,9 s depois,
*"não, às 15h"*. A ferramenta `propor_horario` demora 0,8 s e só **propõe**, sem
gravar nada. O exercício mostra o que cada estratégia de double-texting da aula
faz com essa correção e escolhe uma para a Secretária.

## Desenho do fluxo

```mermaid
flowchart LR
    S((START)) --> A[agenda_agent]
    A -- tools_condition: tool_call --> T["tools<br/>propor_horario (0,8 s)"]
    T --> A
    A -- sem tool_call --> E((END))
```

Grafo ReAct da etapa 1.1 com `MemorySaver`. Quem decide o que fazer com o
segundo turno é o `MultitaskAgentController`, **fora** do grafo:

```text
tempo →        0 s              0,9 s
refuse     T1 14h ─────────────────────────► completo   T2 rejeitado ("thread ocupada")
queue      T1 14h ─────────────────────────► completo ► T2 15h ──────► completo
interrupt  T1 14h ──────── ✗ cancelado ► saneamento ► T2 15h ──────► completo
```

## Peças

| Peça | O que faz aqui |
| --- | --- |
| `propor_horario` | `@tool` assíncrona: `asyncio.sleep(0.8)`, consulta `AGENDA` e devolve a proposta. Não grava nada. Anota em `PROPOSTAS_FEITAS` cada proposta que chegou a ser devolvida, só para a conferência. |
| `build_agenda_graph` | A etapa 1.1, trocando `quote_corporate_trip` por `propor_horario` e o prompt de viagens por um de agenda. |
| `MultitaskAgentController` | Copiado da aula **sem mudanças**. Só o `_log`, omitido na apostila, foi reconstruído (guarda a linha em `event_log` e imprime). |
| `simulate_double_text` | No estilo da aula: grafo novo e thread limpa por estratégia, T1 em background, T2 0,9 s depois, `gather(..., return_exceptions=True)`. |
| `tool_calls_orfaos` / `imprimir_historico` | Usam `get_state(config)` para listar o estado salvo e procurar `tool_call` sem `ToolMessage`. |
| `removidas_pelo_saneamento` | O `submit` descarta o retorno de `sanitize_dangling_tool_calls`; como a classe não podia mudar, o número é lido da linha `[Saneamento Defensivo]` do log. |

## Quadro comparativo (execução de 04/12/2026, `gpt-4o-mini`, `temperature=0`)

| Estratégia | Turno 1 (14h) | Turno 2 (15h) | Propostas geradas | Proposta final | Saneamento |
| --- | --- | --- | --- | --- | --- |
| refuse | `completed` | `rejected` | 14h | **14h** (correção perdida) | – |
| queue | `completed_queued` | `completed_queued` | 14h, depois 15h | 15h | – |
| interrupt (0,9 s) | `cancelled` | `completed` | 15h | **15h** | 0 removidas |
| interrupt* (T2 durante a ferramenta) | `cancelled` | `completed` | 15h | **15h** | 1 removida |

As três conferências do enunciado batem: o refuse termina nas 14h, o queue gera
as duas propostas e o interrupt gera só a das 15h, sem chamada órfã.

## O que o interrupt deixou no estado (`get_state`)

```text
Estado salvo da thread 'agenda-interrupt-ferramenta' (5 mensagens):
  1. HumanMessage agende a visita ao cliente Alfa dia 25 às 14h
  2. HumanMessage não, às 15h
  3. AIMessage    tool_calls=propor_horario({'data_hora': '25/12 15h'})
  4. ToolMessage  Proposta: visita em 25/12 15h (horário livre). Aguardando confirmação; nada foi gravado.
  5. AIMessage    Proposta de visita ao cliente Alfa em 25/12 15h. Aguardando confirmação.
Mensagens removidas pelo saneamento: 1
tool_calls órfãos no estado final: nenhum
```

Três coisas que o teste mostrou:

1. **Aos 0,9 s o saneamento não teve o que remover.** Na primeira execução o
   modelo ainda não tinha respondido ao T1 quando o T2 chegou (o log mostra
   que nenhum nó do T1 concluiu). O corte aconteceu *antes* de existir a
   AIMessage com `tool_call`, então removeu 0. Na aula, com o modelo já
   "aquecido", o T1 chegava na ferramenta. O resultado depende da latência
   do modelo, não só dos 0,9 s.
2. **Por isso há a rodada `interrupt*`.** Nela o T2 só é disparado quando
   `propor_horario` já começou (um `asyncio.Event`). Aí a AIMessage
   `propor_horario('25/12 14h')` está salva sem resposta, e o saneamento a
   remove: **1 mensagem**. Sem ele, o próximo turno receberia erro 400 da
   OpenAI.
3. **A mensagem humana do T1 fica no histórico.** O saneamento remove só a
   AIMessage órfã. O "agende... às 14h" continua lá, e é ele que dá sentido a
   "não, às 15h": o modelo do T2 sabe que se trata do cliente Alfa no dia 25.

## Regra para a Secretária

> **Na mesma conversa, mensagem nova cancela o turno em andamento
> (`interrupt` + saneamento), desde que o turno em andamento ainda não tenha
> gravado nada. Gravação nunca é cortada no meio.**

Motivos:

- **Refuse está fora.** Perde a correção e entrega a proposta errada (14h).
  Pior: a Ana pode confirmar sem perceber.
- **Queue acerta no fim, mas mostra uma proposta que a Ana já cancelou.**
  Gasta tokens e tempo com as 14h e põe duas propostas na tela. Numa
  Secretária que só grava com confirmação, isso convida a confirmar a
  errada.
- **Interrupt é seguro aqui por desenho.** Até a confirmação humana, a
  Secretária só lê e propõe (`propor_horario` não grava). Cancelar no meio
  não deixa efeito colateral; o único resíduo é a AIMessage órfã, e o
  saneamento cuida dela.
- **A exceção é o nó que grava.** Depois do "sim" da Ana, gravar não pode
  ser cancelado no meio. Nesse trecho, a regra muda para *esperar o nó
  terminar e só então tratar a mensagem nova* (o "wait for current node to
  finish" da aula) ou usar `queue`.

**E a ideia híbrida do Eduardo** (interromper, mas pôr o turno antigo na fila
em vez de perdê-lo)? Para **correção**, como aqui, não serve: reexecutar as 14h
depois das 15h seria o problema do queue de novo, só com outra ordem. Ela faz
sentido quando a segunda mensagem é um **pedido a mais** ("e marca também a do
Beta"). O teste mostrou que boa parte disso já vem de graça: o interrupt
mantém a mensagem humana do T1 no histórico, e o modelo do T2 a lê. Por isso
eu não implementaria a fila híbrida agora. Ela exigiria classificar cada
mensagem como correção ou acréscimo, mais uma decisão que pode errar, para um
ganho pequeno.

## Como rodar

```powershell
.venv\Scripts\python "Arquiteturas Multiagentes com LangGraph\aula 30-11\Desafio 1 - A Ana corrige o horario no meio do agendamento\double_text_agenda.py"
```

Precisa de `OPENAI_API_KEY` no `.env` da raiz. Faz cerca de 14 chamadas ao
`gpt-4o-mini`. Sai com código 0 se as 11 verificações passarem.

## Limites

- **Dependente de tempo.** Com 0,9 s fixo, onde o T1 está quando o T2 chega
  depende da latência do modelo. Por isso o número de mensagens saneadas
  pode variar entre execuções (0 ou 1); a rodada `interrupt*` torna esse
  caso determinístico.
- **O LLM pode variar o formato da data.** O prompt pede `'DD/MM HHh'`, e
  `_normalizar` aceita variações simples (`15:00`, `às 15`). Fora disso, a
  ferramenta responde "fora da agenda".
- **`PROPOSTAS_FEITAS` é global.** Isso funciona porque as estratégias rodam
  uma de cada vez. Serve só para a conferência, não faz parte do agente.
- **Não há gravação.** A regra da exceção (não cortar o nó que grava) foi
  argumentada, não testada.
