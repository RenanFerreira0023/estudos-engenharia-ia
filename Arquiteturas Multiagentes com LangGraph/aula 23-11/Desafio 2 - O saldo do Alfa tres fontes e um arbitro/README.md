# Desafio 2 · O saldo do Alfa: três fontes em paralelo e um árbitro

Código: [saldo_alfa_fanout.py](saldo_alfa_fanout.py)

Para responder “Qual o saldo do projeto Alfa?”, três especialistas consultam
fontes diferentes **ao mesmo tempo** e gravam envelopes na memória episódica.
Um detector mede o conflito; se houver, um árbitro decide e, com pouca
confiança, escala para uma pessoa.

Tudo em **Python puro**, com dados fixos e sem LLM: o resultado é determinístico
e não depende de API.

## Desenho do grafo

```mermaid
graph TD;
    __start__([START]) --> agente_mensagens
    __start__ --> agente_financeiro
    __start__ --> agente_agenda
    agente_mensagens --> detectar_conflito
    agente_financeiro --> detectar_conflito
    agente_agenda --> detectar_conflito
    detectar_conflito -.conflito > 0,10.-> arbitro
    detectar_conflito -.alinhado.-> responder
    arbitro -.confiança < 0,75.-> escalonar_humano
    arbitro -.confiança ≥ 0,75.-> responder
    escalonar_humano --> responder
    responder --> __end__([END])
```

Três `add_edge(START, ...)` fazem o **fan-out**;
`add_edge([3 especialistas], "detectar_conflito")` faz o **fan-in**. As setas
tracejadas são `Command(goto=...)`, com o retorno declarado como
`Command[Literal[...]]` para o desenho mostrar as arestas.

## Estado e envelopes

| Chave | Quem grava | Para quê |
| --- | --- | --- |
| `projeto`, `task_id` | entrada | Identificam a tarefa (vão em cada envelope). |
| `orcamento_mensagens` | entrada | Parâmetro para simular os cenários. |
| `memoria_episodica` | os 3 especialistas | `Annotated[list[dict], operator.add]`: os três escrevem no mesmo passo. |
| `conflito` | detector | `abs(mensagens − financeiro) / financeiro`. |
| `confianca`, `precisa_humano`, `parecer` | detector ou árbitro | Decisão e justificativa. |
| `ticket` | escalonamento humano | Pedido de revisão. (Chave extra minha, para separar o ticket da resposta.) |
| `resposta` | responder | Texto final. |

`Envelope` (Pydantic): `sender`, `recipient`, `task_id`, `status`, `payload`
e `timestamp`, como na aula.

| Especialista | Payload (fictício) |
| --- | --- |
| AgenteMensagens | `orcamento` = parâmetro do cenário, `fonte` = M0004, `confirmado` = False |
| AgenteFinanceiro | `orcamento` = 10.000, `pagamentos_confirmados` = 2.000, `confirmado` = True |
| AgenteAgenda | `proxima_visita` = 02/12 às 10h, `tipo` = cobrança |

## Regras e por quê

| Regra | Valor | Justificativa |
| --- | --- | --- |
| Limite de conflito | **0,10** | Mensagens citam valores de forma aproximada (“uns 10 mil”); até 10% é ruído. Acima disso (mais de R$ 11.000 contra R$ 10.000) já sugere renegociação ou erro, que precisa de decisão. |
| Árbitro | Usa o orçamento do **financeiro** | Dado confirmado em sistema pesa mais que uma menção solta em conversa. |
| Confiança | **0,90 − conflito** | Mesmo o financeiro não é 100% (pode estar desatualizado); quanto maior a divergência, maior a chance de a mensagem trazer algo novo. |
| Escalar para humano | confiança **< 0,75** (conflito > 15%) | Uma divergência grande pode ser renegociação real; o sistema não deve decidir sozinho. |

## Como rodar

```powershell
.venv\Scripts\python "Arquiteturas Multiagentes com LangGraph\aula 23-11\Desafio 2 - O saldo do Alfa tres fontes e um arbitro\saldo_alfa_fanout.py"
```

Para testar um valor seu nas mensagens, acrescente `--mensagens 10500` (roda só
esse cenário).

Sem opção, roda três cenários e o teste sem reducer. O enunciado pede dois cenários; o
terceiro (R$ 11.500) mostra o árbitro decidindo **sem** escalar.

## Evidências (28/11/2026)

```text
CENÁRIO 1 · alinhado · mensagens citam R$ 10.000,00
Nós executados: agente_agenda -> agente_financeiro -> agente_mensagens -> detectar_conflito -> responder
Envelopes na memória episódica: 3
Conflito: 0.00 | Confiança: 1.00 | Humano: False
Resposta: Saldo do projeto Alfa: R$ 8.000,00 (orçamento R$ 10.000,00 do financeiro - pagamentos
confirmados R$ 2.000,00). Próxima visita de cobrança: 02/12 às 10h.

CENÁRIO 2 · divergência moderada · mensagens citam R$ 11.500,00
Nós executados: ... -> detectar_conflito -> arbitro -> responder
Conflito: 0.15 | Confiança: 0.75 | Humano: False

CENÁRIO 3 · conflitante · mensagens citam R$ 12.000,00
Nós executados: ... -> detectar_conflito -> arbitro -> escalonar_humano -> responder
Envelopes na memória episódica: 3
Conflito: 0.20 | Confiança: 0.70 | Humano: True
Resposta: Saldo do projeto Alfa: R$ 8.000,00 (...). Divergência de 20%: as mensagens (M0004) citam
R$ 12.000,00, mas o financeiro registra R$ 10.000,00. Valor escolhido: orçamento do financeiro
(confirmado), que pesa mais que a menção em mensagem. Confiança 0.70 = 0,90 - conflito 0.20.
Encaminhado para revisão humana: [TICKET T-ALFA-03] Revisar orçamento do projeto Alfa: confiança 0.70 < 0.75.

Sem reducer -> InvalidUpdateError: At key 'memoria_episodica': Can receive only one value per step.
Use an Annotated key to handle multiple values.

  [OK] Fan-out: os 3 especialistas rodam antes do detector, em qualquer ordem
  [OK] Memória episódica com 3 envelopes nos três cenários
  [OK] Alinhado: saldo R$ 8.000,00
  [OK] Alinhado: árbitro não roda
  [OK] Moderado (15%): árbitro roda e decide sem humano
  [OK] Conflitante: árbitro roda
  [OK] Conflitante: resposta cita as duas fontes e os dois valores
  [OK] Conflitante: confiança < 0,75 escala para humano
  [OK] Sem reducer: InvalidUpdateError
```

**Anotação sobre o teste sem reducer:** sem `operator.add`, a chave aceita um
único valor por passo, e os três especialistas escrevem no mesmo superstep.
O LangGraph recusa a atualização em vez de ficar só com um dos envelopes.

**Problema encontrado ao montar esse teste:** a primeira tentativa deu outro
erro (`Channel 'memoria_episodica' already exists with a different type`). As
funções dos nós estão anotadas com `SaldoState`, e o `add_node` lê essa anotação
como esquema de entrada, misturando os dois estados. A correção foi passar
`input_schema=estado` no `add_node`.

## Limites

- **Sem LLM:** especialistas e árbitro são regras fixas. O árbitro por LLM
  (opcional no enunciado) não foi feito.
- **A pessoa não responde de verdade:** o escalonamento só gera o ticket na
  resposta; o grafo não pausa para esperar a revisão.
- **Saldo sempre pelo financeiro:** como o árbitro sempre escolhe o financeiro,
  o saldo é R$ 8.000 nos três cenários; o que muda é a explicação, a confiança
  e o escalonamento.
