# Plano · Projeto final · Secretária IA multiagente

_Versão 3 · 14/12/2026 · segue o [fluxograma](docs/fluxo_secretaria_multiagente.html) e a rubrica oficial (29 itens)._

**Entrega: 21/12/2026**, segundo a aula de 07/12. ⚠️ O Moodle ainda mostra 14/12, 23:59: confirmar com o professor.

**Enunciado + adendos do professor:** código e relatório em zip no Moodle ou link do Git. Vídeo com tela e
**webcam**, até 10 min, explicando pelo menos um trace. O enunciado fala em Google Drive, mas o professor pediu
**YouTube** (pode ser não listado). São 2 tentativas de envio. O uso de IA precisa ser citado.

**Base fixa:** importa o `Projeto final 2` do bloco 1, sem copiar código. Só dados fictícios. Nada é gravado sem
aprovação humana. Roda também sem chave de API (modo fixture).

## 1. Onde estamos

Rubrica oficial: ✅ pronto · 🔧 código das aulas, falta adaptar · 🆕 código novo · ✍️ só texto.

| Seção | Item | Situação |
| --- | --- | --- |
| 1 | StateGraph com o raciocínio do agente do bloco 1 | ✅ |
| 1 | Persistência com checkpointer e threads | ✅ |
| 1 | Trimming do histórico | ✅ |
| 1 | LLM Call × Chain × Router | ✅ |
| 1 | ReAct com ToolNode e tools_condition | ✅ |
| 1 | Plan-and-Execute comparado com o ReAct | ✅ |
| 2 | Supervisor com subgrafos | ✅ |
| 2 | Padrão de workflow (hierárquico com trecho sequencial) | ✅ |
| 2 | Comparar com outro orquestrador | ✍️ |
| 2 | Cooperação com memória compartilhada | ✅ |
| 2 | Verificação cruzada que muda o resultado | ✅ |
| 3 | A2A | ✅ v2 |
| 3 | ACP se aplica? | ✍️ |
| 3 | Saída estruturada e streaming | ✅ v2 |
| 3 | Checkpoint humano: interrupt, authorize, resume | ✅ v2 |
| 3 | Double-texting | ✅ v2 |
| 3 | Guardrails + riscos do próprio sistema | ✅ código na v2 · ✍️ falta a análise de riscos |
| 4 | Deploy com LangServe ou LangGraph Platform | ✅ LangServe (`api.py`, `scripts/servidor_api.py`) |
| 4 | LangSmith | ✅ v2 (`scripts/avaliar_langsmith.py`) |
| 4 | Supabase com PGVector | ✅ v2 (`vetores.py`, `scripts/supabase_fontes.py`) |
| 4 | Dataset e avaliadores multiagente | ✅ v1 × v2 |
| 4 | Resposta, passo e trajetória | ✅ `avaliar_langsmith.py` |
| 4 | Erro real diagnosticado e corrigido com tracing | ✅ v1 pula fontes (experimento v1 no LangSmith) e visita→fontes (corrigido 17/12) |
| 5 | Nomear o padrão de cada mecanismo | ✍️ |
| 5 | Reconstruir uma parte para corresponder ao padrão | ✅ v2 |
| 5 | Consenso ponderado | ✅ v2 |
| 5 | Auditor ou watchdog | ✅ v2 |
| 5 | Redesenho hierárquico com AgentTool | ✅ v2 |
| 5 | Um componente em dois frameworks | ✅ Fontes em CrewAI (`crewai_fontes/`) |

**Total: 25 prontos · 1 com código pronto e texto pendente · 3 só de texto. Todo o código da rubrica está feito.** Nos 4 prontos da seção 2, falta o documento e uma
segunda rodada real para confirmar.

### A v2 por arquivo (`src/secretaria_lg/`)

| Arquivo | Caixa do fluxograma | Padrão |
| --- | --- | --- |
| `entrada.py` | Entrada: máscara, LLM escolhe a rota, tabela confere a permissão | Agent Router |
| `secretaria.py` | Grafo principal, supervisor em Python, streaming | Supervisor |
| `especialistas.py` | Fontes, Registros e Financeiro como AgentTool | Hierárquico |
| `a2a.py` | Registros pergunta o horário direto a Fontes | A2A |
| `consenso.py` | Pesos: financeiro 0,8, conversa 0,2, limiar 0,6 | Consenso ponderado |
| `auditor.py` | Regras exatas + LLM de outro modelo, até 2 voltas | Instruction Fidelity Auditing |
| `gravacao.py` | Aprovar, editar, rejeitar e gravar | interrupt, authorize, resume |
| `atendimento.py` | Fila por conversa | Double-texting: enfileirar |
| `resiliencia.py` | Nova tentativa nas APIs e alerta de ordem escondida | Watchdog, guardrail |

A v1 (`equipe.py`) fica como a "versão anterior" que a seção 5 pede para diagnosticar.

**Evidência (14/12):** 39 testes sem API; cenários 1 a 6, 9, 10 e 11 com a API real, 27 de 27 nas rodadas 7 a 9.
As rodadas 1 a 6, em `evidencias/v2_rodada*_14-12.log`, guardam as falhas reais e as correções.
A rodada 10 repete o cenário 11 depois de um ajuste: a resposta agora sempre diz que o serviço caiu.

## 2. Ajustes no fluxograma

| # | Ajuste | Por quê |
| --- | --- | --- |
| 1 | **Adotar** o supervisor em Python com Router na entrada | Nossos testes deram razão ao desenho. O supervisor LLM delegou a mesma visita 5 vezes (rodada 1) e ignorou "segundo as mensagens" (rodadas 1 a 7). Serve como o **erro real** com antes e depois. |
| 2 | **Tirar** Planner/Replanner do grafo principal (cenário 8) e mantê-los como experimento | Medimos: ReAct 3/3 com 10 chamadas; Plan-and-Execute 2/3 com 22 a 25. O enunciado pede comparar, não usar os dois. |
| 3 | **Trocar** o exemplo do A2A (cenário 9) | O cadastro do bloco 1 não tem campo de telefone. Novo caso: *"agende a visita da Gama no horário combinado na conversa"*. A conversa fictícia tem 15h e 16h, então o `input-required` surge sozinho. |
| 4 | **Blackboard (cenário 12) vira opcional** | A rubrica pede reconstruir **uma** parte, e já vamos reconstruir o Agent Router. No texto, o estado atual é chamado de "estado compartilhado", sem fingir que é Blackboard. |
| 5 | **Deixar por último** a conferência incremental (cenário 7) | É um bom diferencial, mas nenhum item do enunciado depende dela. |
| 6 | **Manter a versão atual** (`equipe.py`) como v1 e criar a v2 ao lado | A seção 5 pede diagnosticar a versão anterior e redesenhá-la. A v1 é essa versão anterior, com falhas já medidas. |

**Cuidado com o Router:** o enunciado critica o "if/else disfarçado". Na v2, a LLM interpreta o pedido e escolhe a
rota (Agent Router de verdade); o Python só aplica permissões e a ordem de execução.

No fim, o fluxograma é atualizado para mostrar o que foi construído de verdade.

## 3. O que programar

Cada bloco termina com testes sem API, uma rodada real salva em `evidencias/` e um commit.

### Blocos 1, 2 e 3 · ✅ concluídos em 14/12
Grafo principal, A2A, double-texting, guardrails, CEP fora do ar e consenso. Falta só escrever os documentos.

### Bloco 4 · Produção e avaliação
- [x] LangSmith ligado (17/12).
- [x] Dataset de 7 casos, avaliadores de resposta, passo e trajetória (17/12).
- [x] Supabase com PGVector no agente Fontes (17/12): só IDs e vetores no Supabase, texto fica no SQLite, RLS ligado, FAISS local como alternativa sem credenciais.
- [x] API com LangServe (17/12): rotas perguntar e decidir, aprovação humana pela API, RemoteRunnable.
- [x] Fontes no CrewAI (17/12): 10/10 nos dois; CrewAI ~60% mais tokens e 2x mais lento.

- [x] v1 × v2 no mesmo dataset (17/12): v2 1,00 em tudo; v1 erra "segundo as mensagens" 2/2.

**Opcionais:** Blackboard de hipóteses (cenário 12) e conferência incremental (cenário 7).

## 4. Depois do código
1. **Relatório PDF** `renan_ferreira_ai-agents_langgraph-multiagent.pdf`, com os 3 textos que faltam (orquestradores, ACP, padrões), a análise de riscos e a citação do uso de IA.
2. **Estudo**, um bloco por vez: rodar o cenário, ler o trace, explicar com as próprias palavras e responder perguntas.
3. **Vídeo**, com roteiro de até 10 minutos:

| Tempo | O que mostrar |
| --- | --- |
| 1 min | O problema e o fluxograma |
| 3 min | Cenário 3: dois agentes discordam do valor e a resposta muda (delegação real) |
| 2 min | Cenário 2: pausa, editar o horário, aprovar, gravar (confiabilidade) |
| 2 min | O trace do erro real no LangSmith, antes e depois |
| 1 min | Placar da avaliação |
| 1 min | Limites e o que eu faria diferente |

## 5. O que depende do Renan
- **Hoje:** confirmar com o professor o prazo de 21/12, porque o Moodle ainda mostra 14/12.
- **Para o bloco 4:** ~~pôr a conexão do Supabase no `.env`~~ feito em 17/12. Falta trocar as chaves da OpenAI e do LangSmith que apareceram num print.
- **Última aula:** colocar a apostila em `aula 14-12`, se houver desafios.
