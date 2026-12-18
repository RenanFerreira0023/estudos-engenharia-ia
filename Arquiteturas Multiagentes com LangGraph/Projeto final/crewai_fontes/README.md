# Especialista Fontes em CrewAI

Item da seção 5: o mesmo componente em dois frameworks. O componente escolhido é o especialista **Fontes**, que
localiza e cita mensagens da conversa importada. Ele tem duas ferramentas, uma saída estruturada e regras claras, e
dá para conferir a resposta pelo banco.

## Ambiente separado

O CrewAI traz dependências próprias. Por isso ele roda em outro ambiente, `.venv-crewai`, na raiz do repositório,
sem nenhum pacote do LangChain:

```powershell
# na raiz do repositório (estudos-engenharia-ia)
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv-crewai
.\.venv-crewai\Scripts\python.exe -m pip install crewai python-dotenv "psycopg[binary]"
```

## Como rodar

```powershell
# na pasta Projeto final
..\..\.venv-crewai\Scripts\python.exe crewai_fontes\fontes_crew.py execucao\crewai\secretaria.sqlite3 "Liste as 3 mensagens mais recentes da Ana."
..\..\.venv\Scripts\python.exe scripts\comparar_crewai.py --repeticoes 2      # LangGraph × CrewAI
```

## O que é igual e o que muda

| | LangGraph (v2) | CrewAI |
|---|---|---|
| Unidade | Subgrafo ReAct (StateGraph + ToolNode) embrulhado como AgentTool | `Agent` + `Task` + `Crew` |
| Prompt | `REGRAS_COMUNS` + `PROMPT_FONTES` | `backstory` com as mesmas regras |
| Ferramentas | `@tool` do LangChain | `BaseTool` do CrewAI, mesmo SQL do bloco 1 |
| Busca semântica | Supabase (pgvector), FAISS local se cair | Supabase (pgvector) |
| Saída estruturada | `montar_achado` lê as mensagens do subgrafo | `output_pydantic=AchadoFontes` |
| Estado e checkpoint | Explícitos (thread, checkpointer, interrupt) | Ficam dentro do Crew; não há pausa humana no meio |
| Telemetria | LangSmith, quando ligado | Desligada (`CREWAI_DISABLE_TELEMETRY`, `CREWAI_TRACING_ENABLED=false`) |

## Erros reais encontrados ao portar

1. **O agente não sabia a data de hoje.** Na v2, `REGRAS_COMUNS` informa "Agora: …". No CrewAI isso não vinha junto.
   O modelo inventou o período de 2023 a 2023 para "as 3 mais recentes", e a lista voltou vazia. A resposta foi
   "Não encontrei mensagens da Ana", sem erro nenhum à vista.
2. **Esquema estrito.** Mesmo com a data, o modelo continuou preenchendo `inicio` e `fim` com o dia de hoje. O CrewAI
   manda o esquema da ferramenta à OpenAI em modo estrito, em que todo campo é obrigatório. Um campo `str = ""` vira
   "preencha uma string", e o modelo inventa uma. A correção foi `str | None = None`: `null` passou a ser o jeito de
   dizer "sem esse filtro".

Nos dois casos, a ferramenta funcionava quando chamada direto. O erro só aparecia ao espiar os argumentos que o
modelo mandava, no mesmo espírito do trace do LangSmith.

## Cuidados

- Só dados fictícios. A chave da OpenAI e a URL do Supabase vêm do `.env` da raiz e nunca são impressas.
- A permissão é a do bloco 1: a Carla não tem acesso à conversa, e as duas ferramentas devolvem acesso negado.
