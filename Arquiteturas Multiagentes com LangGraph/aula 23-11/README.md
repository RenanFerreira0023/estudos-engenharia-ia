# Aula 23-11 — Multiagentes: supervisor, subgrafos e cooperação

Material: [apostila da aula](./apostila_langgraph_aula_03.html).

## Exercícios

- [Desafio 1 · A secretária com um pesquisador e um redator](./Desafio%201%20-%20A%20secretaria%20com%20um%20pesquisador%20e%20um%20redator/):
  supervisor com um pesquisador acoplado direto (ReAct que compartilha
  `messages`) e um redator com estado privado chamado por wrapper, que só
  entrega o resumo se ele citar um ID de mensagem existente.

- [Desafio 2 · O saldo do Alfa: três fontes e um árbitro](./Desafio%202%20-%20O%20saldo%20do%20Alfa%20tres%20fontes%20e%20um%20arbitro/):
  três especialistas em paralelo (fan-out) gravam envelopes na memória
  episódica; o detector mede o conflito e usa `Command` para ir ao árbitro ou
  à resposta; com confiança baixa, escala para uma pessoa. Tudo em Python puro.

## Conceitos praticados

- **Subgrafo direto:** `add_node("nome", subgraph)`; pai e filho compartilham
  `messages`, e tudo o que o filho produz entra no histórico.
- **Subgrafo por wrapper:** uma função traduz o estado do pai para o estado
  privado do filho e devolve só o resultado final.
- **Supervisor:** `with_structured_output` + `Literal` escolhe o próximo
  especialista ou `FINISH`, com `rationale` para auditoria.
- **`get_graph(xray=True)`:** desenha os subgrafos abertos.
- **Protocolo de cooperação:** `Envelope` tipado (sender, recipient, task_id,
  status, payload, timestamp) gravado na memória episódica.
- **Fan-out / fan-in:** três `add_edge(START, ...)` e `add_edge([...], destino)`;
  o reducer `operator.add` é obrigatório (sem ele, `InvalidUpdateError`).
- **`Command(update=..., goto=...)`:** o nó atualiza o estado e escolhe o próximo.

**Fluxos:**

- Desafio 1: `START → supervisor → (pesquisador | redator) → supervisor → … → FINISH`.
- Desafio 2: `START → 3 especialistas em paralelo → detectar_conflito → (arbitro → escalonar_humano?) → responder → END`.
