# Aula 07-12 — Infraestrutura, avaliação e monitoramento

Material: [apostila da aula](./apostila_langgraph_aula_06.html).

## Exercícios

- [Desafio 1 · A Secretária nova é melhor que a antiga?](./Desafio%201%20-%20A%20Secretaria%20nova%20e%20melhor%20que%20a%20antiga/):
  teste de regressão V1 × V2 com 5 casos e cinco métricas (resposta, passo 1 e trajetória). A V2 vence na resposta
  (100% × 80%) porque a V1 informa "R$ 0,00" para um cliente que não existe. Repetir a thread engana a métrica.

- [Desafio 2 · Do erro no trace ao teste que passa](./Desafio%202%20-%20Do%20erro%20no%20trace%20ao%20teste%20que%20passa/):
  o timeout do CEP quebra o grafo, o `LocalSpanTracer` aponta a ferramenta como causa, e a correção só é aceita
  quando o caso `DS-PROD-01` passa 5 de 5. O teste reprovou a primeira correção e revelou um segundo defeito.
