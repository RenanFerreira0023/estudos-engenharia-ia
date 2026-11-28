# Desafio 1 · A secretária com um pesquisador e um redator

Código: [supervisor_secretaria.py](supervisor_secretaria.py)

Pergunta da Ana: “O que foi combinado sobre o projeto Alfa? Me dê um resumo de
3 linhas citando as mensagens.” Um supervisor coordena dois especialistas, cada
um com um tipo de acoplamento.

Mensagens fictícias: M0003 e M0008 (projeto Beta) e M0004, M0005, M0007 e M0009
(projeto Alfa: orçamento de R$ 10.000, 2 parcelas de R$ 5.000, visita em 20/11
às 10h e relatório semanal).

## Desenho com `get_graph(xray=True)`

```mermaid
graph TD;
    __start__([START]) --> supervisor
    supervisor -.pesquisador.-> p_start
    supervisor -.redator.-> r_gerar
    supervisor -.FINISH.-> __end__([END])
    subgraph pesquisador [pesquisador · direto, compartilha messages]
    p_start([start]) --> p_model(model)
    p_model -.tool_calls.-> p_tools(tools: buscar_mensagens)
    p_tools --> p_model
    p_model -.fim.-> p_end([end])
    end
    subgraph redator [redator · wrapper, estado privado]
    r_gerar(gerar_rascunho) --> r_validar(validar_citacao)
    end
    p_end --> supervisor
    r_validar --> supervisor
```

Recriado da saída `draw_mermaid()` do script. O `xray=True` abriu **os dois**
subgrafos: mesmo chamado dentro de uma função wrapper, o LangGraph detectou o
subgrafo do redator e o desenhou. Esperávamos uma caixa fechada; o estado dele,
porém, continua privado (ver verificações).

## Estados e papéis

| Grafo | Estado | Papel |
| --- | --- | --- |
| Pai (supervisor) | `messages`, `next_worker`, `decisoes` (log com `operator.add`) | Decide quem atua: `SupervisorDecision` com `Literal["pesquisador", "redator", "FINISH"]` + `rationale`. |
| Pesquisador | só `messages` | ReAct com `buscar_mensagens`. Prompt: só traz trechos com ID e **nunca** redige o resumo. |
| Redator | `pedido`, `rascunho`, `cita_fonte` (sem `messages`) | `gerar_rascunho` (LLM) → `validar_citacao` (Python puro: algum `M\d{4}` que exista no dicionário) → fim. |

O **wrapper** junta as mensagens do pai em `pedido`, roda o redator e devolve ao
pai **uma** `AIMessage(name="redator")`: o resumo com “citação VALIDA” ou um
aviso de “citação INVALIDA” sem resumo.

## Por que o redator usa wrapper e o pesquisador não

O pesquisador produz exatamente o que o pai precisa ver: a chamada da ferramenta
e os trechos com ID. Compartilhar `messages` deixa essa trilha no histórico, e o
supervisor e o redator a usam em seguida. O redator, ao contrário, tem trabalho
interno que não interessa ao pai (o pedido montado, o rascunho e a flag da
validação) e uma regra de saída: só entrega o resumo se ele citar uma fonte. O
wrapper isola esse estado, aplica a regra e devolve ao pai uma única mensagem
limpa. Se o redator fosse acoplado direto, o pai receberia rascunhos e não
haveria um ponto para barrar o resumo sem citação.

## Como rodar

```powershell
.venv\Scripts\python "Arquiteturas Multiagentes com LangGraph\aula 23-11\Desafio 1 - A secretaria com um pesquisador e um redator\supervisor_secretaria.py"          # simulado
.venv\Scripts\python "Arquiteturas Multiagentes com LangGraph\aula 23-11\Desafio 1 - A secretaria com um pesquisador e um redator\supervisor_secretaria.py" --real   # gpt-4o-mini
```

O script roda três testes isolados (pesquisador sozinho, `validar_citacao` e
wrapper com rascunho sem ID) e depois o supervisor completo.

## Evidências (28/11/2026, modo SIMULADO)

Supervisor, pesquisador e redator seguem roteiros fixos; a ferramenta, a
validação e o wrapper são os reais.

```text
=== Teste 1 · pesquisador sozinho ===
[M0004] Ana: orçamento do Alfa fechado em R$ 10.000
[M0005] Bruno: no Alfa, pagamento em 2 parcelas de R$ 5.000
[M0007] Bruno: visita ao Alfa dia 20/11 às 10h
[M0009] Ana: cliente do Alfa pediu relatório semanal às sextas

=== Teste 2 · validar_citacao === {'sem ID': False, 'ID inexistente': False, 'ID existente': True}

=== Teste 3 · wrapper com rascunho sem ID ===
[Redator - citação INVALIDA] Resumo não entregue: o rascunho não citou nenhum ID existente.

=== Execução do supervisor ===
[Supervisor] Próximo -> pesquisador | Motivo: Falta buscar as mensagens do Alfa.
[Supervisor] Próximo -> redator | Motivo: Trechos com ID obtidos; falta o resumo.
[Supervisor] Próximo -> FINISH | Motivo: Resumo validado entregue.

=== Resposta final ===
[Redator - citação VALIDA]
- orçamento do Alfa fechado em R$ 10.000 [M0004].
- no Alfa, pagamento em 2 parcelas de R$ 5.000 [M0005].
- visita ao Alfa dia 20/11 às 10h [M0007].

Histórico do pai:
  human              'O que foi combinado sobre o projeto Alfa? ...'
  ai    pesquisador  "tool_calls=['buscar_mensagens']"
  tool  buscar_mensagens '[M0004] Ana: orçamento do Alfa ...'
  ai    pesquisador  '[M0004] Ana: orçamento do Alfa ...'
  ai    redator      '[Redator - citação VALIDA]\n- orçamento do Alfa ...'

  [OK] Pesquisador sozinho traz trechos com ID existente
  [OK] validar_citacao: sem ID=False, ID inexistente=False, existente=True
  [OK] Wrapper não entrega resumo sem citação
  [OK] Decisões na ordem pesquisador -> redator -> FINISH
  [OK] Pai não tem as chaves privadas (pedido, rascunho, cita_fonte)
  [OK] Pai recebeu UMA mensagem do redator e não o pedido interno
  [OK] Resumo final cita ID existente
  [OK] Resumo tem até 3 linhas (3)
```

O histórico mostra a diferença dos acoplamentos: o pesquisador deixou 3
mensagens (chamada, retorno da ferramenta e trechos); o redator deixou 1.

A execução `--real` ainda não foi registrada.

## Limites

- **Simulado:** o supervisor segue uma regra fixa; não prova que a LLM escolheria
  a ordem certa. O risco real é o da seção 4 da aula: o pesquisador redigir o
  resumo e o supervisor ir direto para FINISH. O prompt restringe o papel, e a
  verificação da ordem das decisões detecta se isso acontecer.
- **Validação só confere o ID:** garante que a citação existe, não que o texto
  ao lado do ID diz o mesmo que a mensagem.
- **Sem nova tentativa:** se o redator não citar, o wrapper avisa o pai, mas o
  subgrafo não tenta redigir de novo.
