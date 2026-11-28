# Aula 23-11 — Multiagentes: supervisor, subgrafos e cooperação

Material: [apostila da aula](./apostila_langgraph_aula_03.html).

## Exercícios

- [Desafio 1 · A secretária com um pesquisador e um redator](./Desafio%201%20-%20A%20secretaria%20com%20um%20pesquisador%20e%20um%20redator/):
  supervisor com um pesquisador acoplado direto (ReAct que compartilha
  `messages`) e um redator com estado privado chamado por wrapper, que só
  entrega o resumo se ele citar um ID de mensagem existente.

## Conceitos praticados

- **Subgrafo direto:** `add_node("nome", subgraph)`; pai e filho compartilham
  `messages`, e tudo o que o filho produz entra no histórico.
- **Subgrafo por wrapper:** uma função traduz o estado do pai para o estado
  privado do filho e devolve só o resultado final.
- **Supervisor:** `with_structured_output` + `Literal` escolhe o próximo
  especialista ou `FINISH`, com `rationale` para auditoria.
- **`get_graph(xray=True)`:** desenha os subgrafos abertos.

**Fluxo:** `START → supervisor → (pesquisador | redator) → supervisor → … → FINISH`.
