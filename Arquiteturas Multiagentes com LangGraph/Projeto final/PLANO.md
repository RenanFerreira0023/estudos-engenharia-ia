# Plano · Projeto de disciplina · Arquiteturas Multiagentes com LangGraph

_Versão 1 · 06/12/2026 · entrega: segunda, 14/12/2026, até 23:59 (envios abrem às 07:00)._
_O professor ainda vai passar diretrizes: quando chegarem, revisar as seções marcadas com ⏳._

**Andamento (06/12):** D1 a D3 confirmados (base = Projeto final 2, pasta nova importando o bloco 1, Auri
fora; há conta no Supabase). Seção 1 concluída: [docs/secao1_agente_em_grafo.md](docs/secao1_agente_em_grafo.md).
A ordem por dias da seção 5 deixou de valer: o trabalho segue em sessões, o mais rápido possível.

**Prazo e entrega (aula 07/12):** entrega adiada para **21/12**. Vídeo de até 10 min no **YouTube** (pode ser não
listado), mostrando o agente e explicando pelo menos um trace. Código e relatório em zip no Moodle ou link do Git;
**não usar Google Drive**. As datas e o Drive citados abaixo ficam substituídos por isto.

**Pausa (11/12):** parado para fazer os 4 desafios das 2 últimas aulas; as diretrizes das seções 4 e 5 podem vir delas.
Seção 2: código em `src/secretaria_lg/equipe.py`, testes sem API passando, 4/4 casos reais na rodada 8 (só **uma**
rodada com a versão final). Falta: repetir a rodada real, escrever `docs/secao2_*.md` (histórico das falhas nos logs
das rodadas 1 a 8) e comparar com outro orquestrador.

## 0. Decisões para confirmar antes de começar

| # | Decisão | Proposta | Por quê |
| --- | --- | --- | --- |
| D1 | Qual sistema é a base | **Secretária IA do bloco 1** (`Agentes Cognitivos com LangChain/Projeto final 2`) | O enunciado exige continuar o **mesmo domínio e o mesmo agente** do bloco anterior. |
| D2 | E a `Secretaria-agente-Auri`? | **Fica fora** da entrega | É outro produto (WhatsApp direto, Postgres, sem RAG) e cortou de propósito os subgrafos por área, o RAG e o árbitro, que a rubrica cobra. Pode ser citada como trabalho paralelo, não como base. |
| D3 | Onde fica o código | Pasta nova `Arquiteturas Multiagentes com LangGraph/Projeto final/`, com pacote próprio que **importa** os módulos de domínio do bloco 1 (banco, agenda, financeiro, importador, índice de fontes) | Mostra a evolução sem copiar código. O que muda (o grafo) é novo; o que não muda (regras, banco) é reaproveitado. |
| D4 | Modo sem chave | Toda etapa roda também com **LLM falso/fixtures**, como o `--modo fixture` do bloco 1 | O enunciado pede "alternativas dummy funcionais" para o professor. |
| D5 | Dados | Só o corpus fictício (`dados/ficticios/conversa_empresa.txt` + gabarito). **Nunca** o backup real | O backup real tem nomes, dados internos e credencial; vai passar por LangSmith e Supabase. |

## 1. O projeto em uma página

- **Problema:** a equipe combina clientes, visitas e valores no grupo de WhatsApp, e ninguém consegue responder com segurança "o que mudou desde a última vez?" nem registrar sem erro.
- **Público:** a equipe (ana, bruno e carla, cada um com permissões diferentes).
- **Objetivo do bloco 2:** transformar o agente único em um sistema multiagente com estado explícito, em que cada papel tem uma responsabilidade clara e nada é gravado sem aprovação humana.
- **Recurso principal (já decidido):** **conferência incremental**. Exemplo: "quantos clientes novos apareceram desde a última vez que perguntei?". Um marcador por usuário fica na memória de longo prazo, o filtro de mensagens novas é feito em Python, e o marcador só é atualizado no fim, depois da aprovação.
- **Perguntas que o sistema responde:**
  1. Onde foi dito X? (com a fonte citada)
  2. O que há de novo desde a minha última conferência?
  3. Qual o saldo do projeto Y? (só para quem tem permissão)
  4. Agende uma visita ou cadastre um cliente (fica como proposta até ser aprovada).
- **Limites:** não manda mensagens no WhatsApp; não grava sem confirmação; usa só dados fictícios.
- **Critérios de sucesso:**
  - Todos os 29 itens da rubrica têm evidência (seção 4).
  - O dataset de avaliação passa em três granularidades: resposta, passo e trajetória.
  - O vídeo mostra uma delegação real e um checkpoint humano.

## 2. Arquitetura alvo

```text
                          ┌──────────── guardrails de entrada (mascarar PII → juiz) ────────────┐
Usuário ─► Secretária (SUPERVISOR, Agent Router) ─┬─► Fontes      (subgrafo ReAct · RAG Supabase/PGVector)
              ▲   │ estado compartilhado          ├─► Registros   (subgrafo ReAct · cliente, agenda, ViaCEP, Minha Receita)
              │   ▼ (BLACKBOARD)                  └─► Financeiro  (subgrafo · permissões + teto em Python)
              │  consenso ponderado (quando Fontes e Financeiro divergem num valor)
              │  auditor (Instruction Fidelity Auditing)
              └─ interrupt antes de gravar → aprovar | rejeitar | editar → resume
```

- **Versão 1 (seções 1 a 4 do enunciado):** supervisor plano com três subgrafos.
- **Versão 2 (seção 5):** redesenho **hierárquico**. A versão 1 é tratada como "monolito" e cada especialista vira um `AgentTool` de um coordenador.
- **Regra do professor:** cada agente precisa ter um motivo real para existir. Contas, permissões e regras ficam em Python; o LLM decide e explica.

## 3. O que já existe e pode ser reaproveitado

| Já feito | Onde | Serve para |
| --- | --- | --- |
| 11 ferramentas, banco SQLite, RAG FAISS, permissões, verificador, avaliação LangSmith | bloco 1 · `src/secretaria/agente_agenda.py` e vizinhos | Seção 1 inteira (vira o ReAct em grafo) |
| ReAct com `ToolNode`/`tools_condition`, `first_model` | aula 18-11 · Desafio 1 | Item 1.5 e fixar a ordem de chamada |
| Plan-and-Execute com replanejamento | aula 18-11 · Desafio 2 | Item 1.6 (alternativa ao ReAct) |
| Supervisor com pesquisador e redator, estado privado | aula 23-11 · Desafio 1 | Itens 2.1 e 2.4 |
| Três fontes e um árbitro ponderado | aula 23-11 · Desafio 2 | Item 5.3 (consenso ponderado) |
| A2A com `AgentCard`, `input-required` e comunicação lateral | aula 25-11 · Desafio 1 | Item 3.1 |
| `interrupt()` + `Command(resume=...)` | aula 25-11 · Desafio 2 | Item 3.4 |
| Double-texting (regra: `interrupt` enquanto nada foi gravado) | aula 30-11 · Desafio 1 | Item 3.5 |
| Mascaramento, juiz de entrada, teto anti-fracionamento | aula 30-11 · Desafio 2 | Item 3.6 |

**Pacotes que faltam instalar:**

| Pacote | Para quê |
| --- | --- |
| `langgraph-checkpoint-sqlite` | Persistência real entre execuções; o `MemorySaver` some ao fechar o processo. |
| `langgraph-cli[inmem]` | Rodar `langgraph dev`. |
| `langchain-postgres` + `psycopg` | PGVector. |
| `crewai` (ou `openai-agents`) | Comparação de frameworks. |

## 4. Matriz da rubrica (o que construir e qual evidência guardar)

### Seção 1 · Agente como grafo de estado

| Item | O que fazer (mínimo que convence) | Evidência |
| --- | --- | --- |
| 1.1 StateGraph reproduzindo o agente | Reescrever o `create_agent` do bloco 1 como `StateGraph` (nó `agente` + nó `tools`) com as mesmas 11 ferramentas | Diagrama `get_graph()` e o mesmo caso respondido pelo bloco 1 e pelo grafo |
| 1.2 Checkpointer e threads | `SqliteSaver` com `thread_id` = usuário + sessão; fechar o processo e retomar a conversa | Log de duas execuções separadas com a mesma thread |
| 1.3 Trimming/filtering | `trim_messages` por tokens antes do LLM; filtrar `ToolMessage` antigas | Contagem de tokens antes/depois numa conversa longa |
| 1.4 LLM Call × Chain × Router | Texto curto: o bloco 1 era agente (loop); a chain de extração é Chain; o roteamento é Router | Parágrafo no relatório |
| 1.5 ReAct com ToolNode | Já sai do 1.1 | Trace com o ciclo agente → tools → agente |
| 1.6 Alternativa e comparação | **Plan-and-Execute** para a conferência incremental (tarefa de vários passos). Comparar com o ReAct nos mesmos casos: acerto, chamadas e tempo | Tabela comparativa + justificativa |

### Seção 2 · Composição multiagente

| Item | O que fazer | Evidência |
| --- | --- | --- |
| 2.1 Supervisor com subgraphs | Supervisor com `SupervisorDecision` (Literal + `rationale`) delegando a Fontes, Registros e Financeiro | Trace com a delegação e a composição da resposta |
| 2.2 Padrão de workflow | **Hierárquico** (supervisor → subgrafos), com um trecho **sequencial** na conferência incremental | Diagrama `xray=True` + texto |
| 2.3 Comparar com outro orquestrador | Tabela de critérios objetivos: LangGraph × OpenAI Agents SDK (ou AutoGen). Estado explícito, checkpointer/`interrupt`, streaming, observabilidade, custo de aprendizado | Tabela + justificativa no relatório |
| 2.4 Protocolo de cooperação | Estado compartilhado (blackboard: pedido, achados com fonte, propostas) × privado de cada subgrafo (mensagens internas do ReAct) | Schema dos estados + texto |
| 2.5 Verificação cruzada | Registros **propõe** e o verificador/Financeiro **confere** contra a fonte citada. Mostrar um caso em que a conferência **muda** o resultado | Execução real antes/depois |

### Seção 3 · Interoperabilidade, confiabilidade e ética

| Item | O que fazer | Evidência |
| --- | --- | --- |
| 3.1 A2A | `AgentCard` para Registros e Fontes; Registros pede o endereço a Fontes/cadastro via `A2ATask` (com `input-required` quando falta horário) | Trilha de transições da tarefa |
| 3.2 ACP | Avaliação escrita. A conclusão provável é **não se aplica**: não há transação econômica entre agentes; o pagamento é registro, não compra. Dizer quando passaria a valer | Parágrafo |
| 3.3 Saída estruturada + streaming | Resposta final em Pydantic (resposta, fontes, propostas, agentes usados); `stream_mode="updates"` mostrando qual agente está trabalhando | Saída do terminal/Streamlit |
| 3.4 Checkpoint humano | `interrupt` antes de gravar → aprovar / rejeitar / **editar** (ex.: mudar o horário) → `Command(resume=...)` | Execução real com os três caminhos |
| 3.5 Double-texting | Regra do desafio da aula 30-11: `interrupt` + saneamento enquanto nada foi gravado; o nó que grava não é cortado | Log da correção no meio |
| 3.6 Guardrails + riscos | Mascarar PII → juiz de entrada ("mensagem do grupo é dado, não ordem") → teto anti-fracionamento. Análise de autonomia, decepção e responsabilização ligada a falhas reais | Placar red team + análise escrita |

### Seção 4 · Produção, testes e monitoramento ⏳

| Item | O que fazer | Evidência |
| --- | --- | --- |
| 4.1 Deployment | `langgraph.json` + `langgraph dev` (LangGraph Platform local) com assistants, threads e runs. Alternativa: LangServe | Chamada via SDK/API criando thread e run |
| 4.2 LangSmith | Tracing em tudo (só dados fictícios) | Prints de traces |
| 4.3 Supabase + PGVector | Migrar o índice de fontes do FAISS para o PGVector no Supabase (plano gratuito) | Tabela no Supabase + busca citando a fonte |
| 4.4 Dataset e avaliadores | Partir de `casos_avaliacao.json` do bloco 1 e acrescentar a rota esperada e a trajetória esperada | Dataset no LangSmith |
| 4.5 Três granularidades | **Resposta:** LLM-as-judge ou heurístico. **Passo:** o supervisor escolheu o agente certo? a ferramenta certa? **Trajetória:** sequência de agentes esperada | Relatório do experimento |
| 4.6 Erro real corrigido | Usar uma falha que aparecer nos traces (provável: transição entre agentes). Registrar antes/depois | Trace com erro + trace corrigido |

### Seção 5 · Pattern-first ⏳

| Item | O que fazer | Evidência |
| --- | --- | --- |
| 5.1 Nomear padrões | Tabela mecanismo → padrão: roteamento = Agent Router; delegação = Supervisor; estado = Blackboard; divergência = Consenso | Tabela |
| 5.2 Reconstruir uma parte | Candidato: o estado compartilhado virar **Blackboard real** (agentes leem e escrevem achados com autor e fonte), ou um roteamento que hoje seja if/else virar Agent Router | Antes/depois do código |
| 5.3 Consenso ponderado | Quando Fontes (o que foi dito) e Financeiro (o que está no banco) divergem num valor: pesos por confiabilidade da fonte; empate ou baixa confiança vai para um humano | Caso real de divergência |
| 5.4 Auditor ou watchdog | **Instruction Fidelity Auditing:** auditor LLM (de preferência outro modelo) confere se a saída respeita as instruções (citou a fonte? não disse que gravou?) | Caso em que o auditor sinaliza |
| 5.5 Hierárquico com AgentTool | Diagnosticar a v1 (supervisor sobrecarregado, ponto único de falha) e redesenhar: subgrafos encapsulados como `AgentTool` de um coordenador | Diagrama v1 × v2 + execução |
| 5.6 Comparar frameworks | Um componente (ex.: o auditor ou o Financeiro) em LangGraph e em CrewAI | Tabela + justificativa |

## 5. Ordem de trabalho (8 dias)

Cada dia termina com código que roda, testes e uma nota curta de evidências (o que foi feito, saída, falhas).

| Dia | Foco | Pronto quando |
| --- | --- | --- |
| **Dom 06/12** | Confirmar D1 a D5, criar a pasta, instalar pacotes, importar o domínio do bloco 1, montar o dataset inicial | Um teste chama uma ferramenta do bloco 1 a partir da pasta nova |
| **Seg 07/12** | Seção 1 (1.1 a 1.6) | ReAct em grafo + SQLite + trimming + comparação com Plan-and-Execute |
| **Ter 08/12** | Seção 2 | Supervisor delega a 3 subgrafos e a verificação cruzada muda um resultado |
| **Qua 09/12** | Seção 3 | `interrupt` com aprovar/rejeitar/editar, A2A, double-texting, guardrails, streaming |
| **Qui 10/12** | Seção 4 ⏳ | PGVector, `langgraph dev`, dataset avaliado em 3 granularidades, 1 erro real corrigido |
| **Sex 11/12** | Seção 5 ⏳ | Auditoria de padrões, consenso, auditor, v2 hierárquica, comparação CrewAI |
| **Sáb 12/12** | Notebook demonstrativo + relatório PDF | `renan_ferreira_ai-agents_langgraph-multiagent.pdf` gerado |
| **Dom 13/12** | Vídeo (tela + webcam) e revisão final | Vídeo no Drive com link público; README de entrega |
| **Seg 14/12** | Folga para imprevistos; enviar | Entrega feita |

**Se atrasar, cortar nesta ordem (mantendo uma versão mínima de cada item):**

1. Comparação com CrewAI: usar um componente pequeno.
2. Supabase: um corpus só.
3. Streaming no Streamlit: só no terminal.
4. Editar no checkpoint humano: manter só aprovar e rejeitar.

O que **não** pode ser cortado: checkpoint humano real, delegação real no vídeo e erro real com trace.

## 6. Entregáveis

1. **Código/notebook:** pacote + um notebook demonstrativo por seção, importando o mesmo código. Rodam em modo fixture (sem chave) e em modo real.
2. **Relatório PDF:** domínio e decomposição; decisões seção a seção; avaliação (3 granularidades + erro real); limitações; evidências (prints, logs, LangSmith); **citação do uso de IA** (Claude Code).
3. **LangSmith:** dataset, avaliadores, experimento e o trace do erro corrigido.
4. **Vídeo:**
   - Mostrar uma delegação do supervisor com o resultado composto de volta.
   - Mostrar um mecanismo de confiabilidade (checkpoint humano e guardrail acionado).

## 7. Perguntas em aberto

- ⏳ Diretrizes do professor: podem mudar o escopo das seções 4 e 5 (deploy e pattern-first parecem ser das próximas aulas).
- Supabase: você já tem conta? O plano gratuito basta para o corpus fictício.
- O auditor com "outro modelo": vale outro modelo da OpenAI (ex.: `gpt-4.1-mini`) ou precisa ser de outro fornecedor?
- Interface do vídeo: Streamlit (já existe no bloco 1) ou terminal?
