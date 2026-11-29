# Aula 25-11 — Avaliação e comunicação multiagente (A2A)

Material: [apostila da aula](./apostila_langgraph_aula_04.html).

## Exercícios

- [Desafio 1 · A agenda pede ajuda ao cadastro por A2A](./Desafio%201%20-%20A%20agenda%20pede%20ajuda%20ao%20cadastro%20por%20A2A/):
  a Secretária pede uma visita sem horário. A agenda devolve `input-required`
  com uma pergunta e, depois da resposta, consulta o endereço direto com o
  cadastro (comunicação lateral). Um cliente inexistente termina em `failed`.

- [Desafio 2 · Registrar um pagamento só com aprovação](./Desafio%202%20-%20Registrar%20um%20pagamento%20so%20com%20aprovacao/):
  grafo `verificar → aprovar → registrar` com checkpointer. Acima de R$ 1.000,
  `aprovar` chama `interrupt()` e espera `Command(resume="approved" | "rejected")`;
  abaixo, entra como `auto_approved` sem pausa.

## Conceitos praticados

- **`AgentCard` + `AgentSkill`:** o manifesto do agente, com skills e tags
  usadas na descoberta.
- **`A2ATask`:** unidade de trabalho com cinco estados; `transition` grava de
  onde veio, para onde foi e uma nota.
- **`A2ADiscoveryRegistry`:** `register`, `discover_by_tag` e `send_task`
  (destinatário desconhecido → `failed`).
- **Clarificação multiturno:** faltou dado → `input-required` com pergunta, e a
  mesma tarefa é reenviada.
- **Comunicação lateral:** um especialista chama outro sem passar pelo
  coordenador.
- **Human-in-the-loop:** `interrupt()` condicional dentro do nó, retomada com
  `Command(resume=...)`, `get_state` mostrando `next` e o estado salvo durante a
  pausa (exige `MemorySaver` + `thread_id`).

**Fluxos:**

- Desafio 1: `Secretaria → AgendaAgent (input-required) → Secretaria responde → AgendaAgent → CadastroAgent → AgendaAgent → completed | failed`.
- Desafio 2: `START → verificar → aprovar (interrupt se > R$ 1.000) → registrar → END`.
