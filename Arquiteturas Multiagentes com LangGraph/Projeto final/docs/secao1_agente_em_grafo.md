# Seção 1 · O agente do bloco 1 como grafo de estado

Código: [agente_react.py](../src/secretaria_lg/agente_react.py) ·
[plan_execute.py](../src/secretaria_lg/plan_execute.py) ·
[base.py](../src/secretaria_lg/base.py) (ponte com o bloco 1) ·
testes sem API: [test_secao1_react.py](../tests/test_secao1_react.py)

## 1.1 e 1.5 · O mesmo agente, agora com o ciclo explícito

```text
Bloco 1:  create_agent(modelo, 11 ferramentas, system_prompt)    → loop escondido na biblioteca
Bloco 2:  START → agente ──tools_condition──► tools (ToolNode) ──► agente ... ──sem tool_call──► END
```

- **Mesmas peças do bloco 1:** as 11 ferramentas (`criar_ferramentas_agenda`) e o prompt
  (`montar_prompt_agenda`) são **importados** do bloco 1, não copiados. Só a orquestração é nova.
- **O que o grafo deixa ver:** cada passo agora é um nó com estado próprio, que pode ser inspecionado
  (`get_state`), interrompido e composto com outros grafos. É o que as seções 2 e 3 vão usar.
- **Evidência ([log](../evidencias/secao1_persistencia_06-12.log)):** no mesmo pedido ("O cliente Alfa
  está cadastrado?"), o grafo e o `create_agent` chamaram a mesma ferramenta (`buscar_cliente`) e deram a
  mesma resposta.

## 1.2 · Persistência entre execuções

`SqliteSaver` grava os checkpoints em arquivo. O `thread_id` é `usuario:sessao`, então ana e bruno nunca
compartilham conversa.

O [script](../scripts/secao1_demo.py) roda dois **processos** Python separados na mesma thread:

| Processo | PID | Mensagens no checkpoint antes | Pedido | Resultado |
| --- | --- | --- | --- | --- |
| 1 | 17812 | 0 | "O cliente Alfa está cadastrado?" | `buscar_cliente` → Alfa Serviços |
| 2 | 16008 | **4** | "Qual cliente eu mencionei nesta conversa?" | "Alfa Serviços", **sem ferramenta** |

O processo 2 só sabe a resposta porque leu a conversa do arquivo. O teste
`test_conversa_retomada_depois_de_fechar_o_checkpointer` confere o mesmo sem API, e confere também que a
thread de outro usuário começa vazia.

## 1.3 · Gestão do histórico (trimming)

O estado guarda a conversa inteira; o LLM recebe só uma **janela recortada** (`recortar_historico`):

- `trim_messages(strategy="last")` com 2.500 tokens, contados por `count_tokens_approximately`.
- `start_on="human"` impede que a janela comece numa `ToolMessage` cujo pedido ficou de fora; a OpenAI
  recusaria a chamada (erro 400).
- No teste, 30 turnos com ferramentas (cerca de 9.700 tokens) viram uma janela de no máximo 1.500 tokens,
  que começa numa `HumanMessage`, termina na pergunta atual e não tem `ToolMessage` órfã.

Por que recortar só na entrada do LLM: o histórico completo continua salvo para auditoria e para a
conferência incremental, e o custo por chamada fica limitado.

## 1.4 · Onde o agente fica no espectro LLM Call × Chain × Router

| Peça do sistema | Posição | Por quê |
| --- | --- | --- |
| Extração de registros do bloco 1 (`chain_extracao`) | **Chain** | Passos fixos: lote de mensagens → prompt → saída estruturada → validação. O LLM não escolhe o caminho. |
| Roteamento do bloco 1 (`roteamento.py`) | **Router** | O LLM (ou a regra) escolhe **uma** rota entre opções fixas, e o fluxo não volta. |
| **Agente ReAct em grafo** | **Além do Router: agente** | O LLM escolhe a cada passo **se** chama ferramenta, **qual**, e **quando parar**. A aresta `tools → agente` cria um ciclo que Chain e Router não têm. |

Conclusão: o atendimento da Secretária está no ponto mais autônomo do espectro (agente com ciclo de
ferramentas). Por isso ele precisa de limites fora do LLM: as permissões estão nas ferramentas, e
gravar exige confirmação humana.

## 1.6 · Arquitetura alternativa: Plan-and-Execute × ReAct

O Plan-and-Execute (adaptado do desafio da aula 18/11) tem três passos: `planejar` (lista de etapas
estruturada), `executar` (o **mesmo** ReAct, uma etapa por vez) e `replanejar`. O
[script](../scripts/secao1_comparacao.py) roda os mesmos 3 pedidos nas duas arquiteturas, cada um num
banco novo. O acerto é conferido pelo **banco e pela trajetória**, não pelo texto do modelo.

| Caso | Critério | ReAct | Plan-and-Execute |
| --- | --- | --- | --- |
| C1 · "O cliente Alfa está cadastrado?" | cita Alfa, usou `buscar_cliente` | ✅ 2 LLM · 4,1 mil tokens | ✅ 4 LLM · 5,1 mil tokens |
| C2 · agendar visita 21/12 10h, CEP + número | 1 proposta pendente no banco às 10h | ✅ 4 LLM · 9,4 mil | ❌ 8–11 LLM · 10,6–16 mil |
| C3 · contagem + "em qual mensagem" | cita a mensagem 4 e usou as duas ferramentas | ✅ 4 LLM · 7,6 mil | ✅ 10 LLM · 15,6 mil |
| **Total (2 rodadas)** | | **3/3 nas duas** · 10 LLM · ~21 mil tokens · ~16 s | **2/3 nas duas** · 22–25 LLM · 31–37 mil · 24–29 s |

Logs: [rodada 1](../evidencias/secao1_comparacao_rodada1_06-12.log) ·
[rodada 2](../evidencias/secao1_comparacao_rodada2_06-12.log).

**Por que o Plan-and-Execute falhou no C2 (nas duas rodadas):**

- O plano parou antes de `propor_visita`.
- Cada etapa roda isolada e termina com "Pronto para prosseguir?". O replanejador lê isso como fim e
  declara o pedido concluído sem a proposta.
- Numa execução de depuração, o replanejador ainda devolveu "incompleto" com a fila vazia, e o grafo
  terminava **sem resposta**. Esse bug foi corrigido: sem etapas restantes, o grafo sintetiza a resposta
  a partir do que foi feito.

**Decisão: o ReAct fica como raciocínio base dos especialistas.**

- **O ReAct encaixa melhor:** os pedidos da Secretária são curtos, e cada passo depende do ID devolvido
  pelo anterior (cliente → disponibilidade → CEP → proposta). Isso é exatamente o ciclo
  observar-e-decidir do ReAct.
- **O Plan-and-Execute custa mais e quebra no passo principal:** gastou 2 a 2,5 vezes mais chamadas e
  tokens, e a separação planejar/executar fez perder a etapa que importava.
- **Onde o Plan-and-Execute pode valer:** na **conferência incremental**, que tem etapas fixas e
  conhecidas (filtrar mensagens novas → extrair → comparar com o banco → propor). Lá, o plano pode ser
  montado em Python, sem LLM planejador. A ideia fica para a seção 2.

## Como rodar

```powershell
# da pasta Projeto final, com a .venv da raiz do repositório
..\..\.venv\Scripts\python -m unittest discover -s tests     # sem API
..\..\.venv\Scripts\python scripts\secao1_demo.py            # API real: persistência em 2 processos
..\..\.venv\Scripts\python scripts\secao1_comparacao.py      # API real: ReAct × Plan-and-Execute (~40 chamadas)
```
