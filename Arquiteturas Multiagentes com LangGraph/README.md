# Arquiteturas Multiagentes com LangGraph

Estudos e exercícios da disciplina de grafos com LangGraph. O [guia principal](../README.md#guia-de-estudo-por-exercício)
explica os conceitos e o fluxo de cada exercício.

## Mapa dos conceitos

| Aula | Exercício | O que estamos estudando |
| --- | --- | --- |
| 16-11 | [A recepção lembra de cada conversa](./aula%2016-11/Desafio%201%20-%20A%20recepcao%20lembra%20de%20cada%20conversa/) | TypedDict/Annotated com add_messages, StateGraph com um nó entre START e END, MemorySaver/thread_id, get_state/update_state e limite da memória em RAM. |
| 16-11 | [A secretária consulta o manual certo](./aula%2016-11/Desafio%202%20-%20A%20secretaria%20consulta%20o%20manual%20certo/) | input_schema/output_schema, RouteDecision com Literal e with_structured_output, duas InMemoryVectorStore, add_conditional_edges, stream da rota e rejeição de rótulo inválido. |
| 18-11 | [O balcão consulta o catálogo antes de pensar](./aula%2018-11/Desafio%201%20-%20O%20balcao%20consulta%20o%20catalogo%20antes%20de%20pensar/) | @tool com docstring, bind_tools, ToolNode/tools_condition, laço ReAct, nó first_model com AIMessage/ToolCall/uuid4, stream com perf_counter e comparação de chamadas e tempo. |
| 18-11 | [Orçamento em etapas com replanejamento](./aula%2018-11/Desafio%202%20-%20Orcamento%20em%20etapas%20com%20replanejamento/) | Plan-and-Execute: PlanSchema/ReplanDecision com with_structured_output, subgrafo ReAct como executor, past_steps com operator.add, limite de rodadas e parada segura com SKU inexistente. |
| 23-11 | [A secretária com um pesquisador e um redator](./aula%2023-11/Desafio%201%20-%20A%20secretaria%20com%20um%20pesquisador%20e%20um%20redator/) | Supervisor com SupervisorDecision (Literal + rationale), pesquisador como subgrafo direto (ReAct com messages), redator com estado privado via wrapper, validação de citação em Python e get_graph(xray=True). |
| 23-11 | [O saldo do Alfa: três fontes e um árbitro](./aula%2023-11/Desafio%202%20-%20O%20saldo%20do%20Alfa%20tres%20fontes%20e%20um%20arbitro/) | Envelope (Pydantic), memória episódica com operator.add, fan-out/fan-in, Command(update, goto), árbitro com regra ponderada, escalonamento humano e InvalidUpdateError sem reducer. |
| 25-11 | [A agenda pede ajuda ao cadastro por A2A](./aula%2025-11/Desafio%201%20-%20A%20agenda%20pede%20ajuda%20ao%20cadastro%20por%20A2A/) | AgentCard/AgentSkill, A2ATask com transition e history, A2ADiscoveryRegistry (discover_by_tag, send_task), clarificação multiturno com input-required e comunicação lateral entre agentes. |
| 25-11 | [Registrar um pagamento só com aprovação](./aula%2025-11/Desafio%202%20-%20Registrar%20um%20pagamento%20so%20com%20aprovacao/) | Human-in-the-loop com interrupt() condicional, Command(resume=...), MemorySaver/thread_id, get_state (next e estado salvo na pausa) e stream_mode="updates". |
