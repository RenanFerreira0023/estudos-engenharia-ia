# Desafio 1 · A agenda pede ajuda ao cadastro por A2A

Código: [agenda_cadastro_a2a.py](agenda_cadastro_a2a.py)

A Ana pede “agende uma visita ao cliente Alfa no dia 25”. O AgendaAgent precisa
do **horário**, que a Ana não disse, e do **endereço**, que está com o
CadastroAgent. O exercício mostra os dois comportamentos do A2A vistos na aula:

- **Clarificação multiturno:** sem horário, a agenda devolve `input-required`
  com uma pergunta, em vez de inventar um horário.
- **Comunicação lateral:** com o horário, a própria agenda descobre o cadastro
  pela tag `cliente` e fala com ele direto, sem passar pela Secretária.

Tudo em **Python puro**, sem LLM nem servidor.

## Desenho do fluxo

```mermaid
sequenceDiagram
    participant S as Secretaria (coordenadora)
    participant R as A2ADiscoveryRegistry
    participant A as AgendaAgent
    participant C as CadastroAgent
    S->>R: discover_by_tag("agenda")
    S->>A: propose_visit {cliente, dia}
    A-->>S: input-required + pergunta do horário
    S->>A: mesma tarefa + horario="14h"
    A->>R: discover_by_tag("cliente")
    A->>C: find_client {cliente} (tarefa lateral)
    C-->>A: completed + endereço (ou failed)
    A-->>S: completed + proposta (ou failed)
```

Ciclo de vida da tarefa da agenda:
`submitted → working → input-required → working → completed | failed`.

## Peças

| Peça | O que faz aqui |
| --- | --- |
| `AgentSkill`, `AgentCard`, `A2ATask`, `A2ADiscoveryRegistry` | Copiados da seção 4 da apostila. |
| `AgentCapabilities`, `AgentAuthentication`, `StateTransition` | Omitidos na apostila. Escrevi uma versão mínima, só com os campos usados. |
| `cadastro_card` | Skill `find_client`, tags `cliente` e `cadastro`. |
| `agenda_card` | Skill `propose_visit`, tags `agenda` e `visita`. |
| `cadastro_handler` | Devolve CNPJ, CEP e endereço. Cliente inexistente → `failed` com erro, sem endereço. |
| `agenda_handler` | Sem `horario` → `input-required`. Com horário → tarefa lateral ao cadastro → `completed` com a proposta, ou `failed` se o cadastro falhar. |
| `secretaria_coordenadora` | Envia sem horário, responde “14h”, reenvia a **mesma** tarefa e imprime a trilha. |

## Decisões

| Decisão | Por quê |
| --- | --- |
| O handler da agenda é criado por `criar_agenda_handler(registry)` | Na aula o handler usa um `registry` global. Aqui ele recebe o registro por closure, para que cada caso (Alfa e Zeta) tenha o seu registro e a sua trilha. |
| A agenda termina em `failed` quando a lateral falha | A agenda não pode propor uma visita sem endereço. Repassa o erro do cadastro e o `lateral_task_id`, para rastrear a causa. |
| `gravada: False` na proposta | O enunciado pede proposta, não gravação. Confirmar e gravar fica para a Secretária ou para uma pessoa. |
| Reenvio com o mesmo objeto de tarefa | Por isso o `task_id` se mantém e a trilha mostra um ciclo só, com `input-required` no meio. O `send_task` não duplica a tarefa no `task_log`. |

## Como rodar

```powershell
.venv\Scripts\python "Arquiteturas Multiagentes com LangGraph\aula 25-11\Desafio 1 - A agenda pede ajuda ao cadastro por A2A\agenda_cadastro_a2a.py"
```

Sem opção, roda os casos Alfa e Zeta e as verificações. Para testar outro
cliente ou horário, use `--cliente Beta --horario 9h` (roda só esse caso).

## Evidências (29/11/2026)

```text
CASO 1 · cliente Alfa
[A2A Multi-turn] AgendaAgent pediu clarificação: Para a visita ao cliente Alfa no dia 25, qual horário devo propor?
[Secretaria] Respondendo com horario='14h' e reenviando task-5f5392c1...

=== Trilha de Tarefas e Transições de Estado A2A ===
- task-5f5392c1 | Secretaria -> AgendaAgent (propose_visit) | submitted -> working -> input-required -> working -> completed
- task-e5f9b12e | AgendaAgent -> CadastroAgent (find_client) | submitted -> working -> completed

Resultado: completed {'proposta': {'cliente': 'Alfa', 'dia': '25', 'horario': '14h',
'endereco': 'Av. Paulista, 1000', 'cep': '01310-100'}, 'gravada': False, 'lateral_task_id': 'task-e5f9b12e'}

CASO 2 · cliente Zeta (não existe)
=== Trilha de Tarefas e Transições de Estado A2A ===
- task-028f47c0 | Secretaria -> AgendaAgent (propose_visit) | submitted -> working -> input-required -> working -> failed
- task-0fbf200a | AgendaAgent -> CadastroAgent (find_client) | submitted -> working -> failed

Resultado: failed {'erro': "Cliente 'Zeta' não cadastrado.", 'lateral_task_id': 'task-0fbf200a'}

Verificações:
  [OK] Alfa: a trilha tem 2 tarefas
  [OK] Alfa: agenda passa por input-required e volta a working
  [OK] Alfa: reenvio usa a mesma tarefa (1 task_id da agenda)
  [OK] Alfa: lateral vai de AgendaAgent para CadastroAgent
  [OK] Alfa: proposta com 14h e Av. Paulista, 1000, não gravada
  [OK] Zeta: a trilha tem 2 tarefas
  [OK] Zeta: lateral termina em failed
  [OK] Zeta: agenda termina em failed sem endereço inventado
```

Os `task_id` mudam a cada execução (`uuid4`).

## Onde isso entra no projeto (item “A2A” da rubrica)

Na Secretária IA, a Secretária seria a coordenadora, e a agenda e o cadastro
seriam agentes publicados com `AgentCard`. Quando a agenda precisa de um dado
que não é dela, como o endereço do cliente, ela o descobre pela tag e pede
direto ao dono, sem sobrecarregar a Secretária. Quando falta um dado do
usuário, como o horário, ela devolve `input-required`, e a Secretária pergunta
à Ana. A trilha de transições serve de auditoria: mostra quem pediu o quê, a
quem, e onde a tarefa parou.

## Limites

- **Tudo local:** registro e handlers rodam no mesmo processo. Não há HTTP,
  autenticação real nem `/.well-known/agent-card.json`; em produção, o pacote
  oficial `a2a-sdk` cuida disso.
- **A resposta da Ana é fixa:** o “14h” entra como parâmetro, como o
  `user_clarification_region` da aula; não é perguntado na hora.
- **Horário não é validado:** qualquer texto vale (“14h”, “amanhã”).
- **Descoberta pega o primeiro card** da tag; com dois cadastros, não há
  critério de escolha.
