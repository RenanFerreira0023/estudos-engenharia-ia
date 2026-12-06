# Aula 30-11 — Concorrência (double-texting), fork & merge e guardrails

Material: [apostila da aula](./apostila_langgraph_aula_05.html).

## Exercícios

- [Desafio 1 · A Ana corrige o horário no meio do agendamento](./Desafio%201%20-%20A%20Ana%20corrige%20o%20horario%20no%20meio%20do%20agendamento/):
  "agende às 14h" e, 0,9 s depois, "não, às 15h". O mesmo `MultitaskAgentController`
  da aula roda `refuse` (fica 14h), `queue` (14h e depois 15h) e `interrupt`
  (só 15h, com saneamento da `tool_call` órfã). Regra escolhida: `interrupt`
  enquanto nada foi gravado.

- [Desafio 2 · Guardrails em camadas para os lançamentos](./Desafio%202%20-%20Guardrails%20em%20camadas%20para%20os%20lancamentos/):
  `mascarar → juiz_entrada → limite → propor_lancamento`. Regex tira CPF e
  telefone antes de qualquer LLM, o juiz dá recusa neutra à injeção copiada do
  grupo, e o teto acumulado em Python barra o 750 + 750 que o juiz deixou
  passar. Suíte de 7 casos: 7/7, 0 falsos positivos.
