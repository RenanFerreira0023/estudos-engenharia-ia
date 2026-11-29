"""Desafio 1 · A agenda pede ajuda ao cadastro por A2A (aula 25/11).

Dois comportamentos do A2A, sem LLM e sem servidor:

    Secretaria --propose_visit--> AgendaAgent --find_client (lateral)--> CadastroAgent
        ^   (1) sem horário: input-required + pergunta       |
        +--- (2) responde "14h" e reenvia a MESMA tarefa      +--> endereço ou failed

Contratos copiados da aula (seção 4). AgentCapabilities, AgentAuthentication e
StateTransition foram omitidos na apostila: aqui são uma versão mínima minha.

Como rodar (a partir da raiz do repositório, com a .venv):
    python "Arquiteturas Multiagentes com LangGraph/aula 25-11/Desafio 1 - A agenda pede ajuda ao cadastro por A2A/agenda_cadastro_a2a.py"
    ... agenda_cadastro_a2a.py --cliente Beta --horario 9h   # um caso com seus valores
"""

import sys
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field

Estado = Literal["submitted", "working", "input-required", "completed", "failed"]

# Dados fictícios
CLIENTES = {"Alfa": {"cnpj": "12.345.678/0001-90", "cep": "01310-100", "endereco": "Av. Paulista, 1000"}}


# ---------------------------------------------------------------------------
# 1) Contratos (versão da aula)
# ---------------------------------------------------------------------------
class AgentCapabilities(BaseModel):          # reconstrução mínima (omitida na apostila)
    streaming: bool = False
    pushNotifications: bool = False
    stateTransitionHistory: bool = True


class AgentAuthentication(BaseModel):        # reconstrução mínima (omitida na apostila)
    schemes: list[str]


class StateTransition(BaseModel):            # reconstrução mínima (omitida na apostila)
    from_state: str
    to_state: str
    note: str


class AgentSkill(BaseModel):
    id: str
    name: str
    description: str
    tags: list[str]
    examples: list[str]


class AgentCard(BaseModel):
    """Manifesto JSON padronizado publicado por um agente compativel com A2A."""
    name: str
    description: str
    url: str
    version: str = "1.0.0"
    capabilities: AgentCapabilities = Field(default_factory=AgentCapabilities)
    authentication: AgentAuthentication
    defaultInputModes: list[str] = Field(default_factory=lambda: ["application/json", "text/plain"])
    defaultOutputModes: list[str] = Field(default_factory=lambda: ["application/json"])
    skills: list[AgentSkill]


class A2ATask(BaseModel):
    """Unidade formal de trabalho trocada entre agentes no protocolo A2A."""
    task_id: str = Field(default_factory=lambda: f"task-{uuid.uuid4().hex[:8]}")
    sender: str
    recipient: str
    skill_id: str
    status: Estado = "submitted"
    payload: dict = Field(default_factory=dict)
    clarification_prompt: Optional[str] = None
    result: Optional[dict] = None
    history: list[StateTransition] = Field(default_factory=list)

    def transition(self, new_state: Estado, note: str):
        self.history.append(StateTransition(from_state=self.status, to_state=new_state, note=note))
        self.status = new_state


class A2ADiscoveryRegistry:
    """Catalogo de descoberta que armazena Agent Cards e roteia chamadas A2A."""

    def __init__(self):
        self.cards: dict[str, AgentCard] = {}
        self.handlers: dict[str, callable] = {}
        self.task_log: list[A2ATask] = []

    def register(self, card: AgentCard, handler: callable):
        self.cards[card.name] = card
        self.handlers[card.name] = handler

    def discover_by_tag(self, tag: str) -> list[AgentCard]:
        return [card for card in self.cards.values() if any(tag in skill.tags for skill in card.skills)]

    def send_task(self, task: A2ATask) -> A2ATask:
        if task.recipient not in self.handlers:
            task.transition("failed", f"Agente '{task.recipient}' nao encontrado no registro.")
            return task
        updated = self.handlers[task.recipient](task)
        if updated not in self.task_log:
            self.task_log.append(updated)
        return updated


# ---------------------------------------------------------------------------
# 2) Cards (só a forma de falar com cada agente)
# ---------------------------------------------------------------------------
cadastro_card = AgentCard(
    name="CadastroAgent",
    description="Guarda os dados cadastrais dos clientes (CNPJ, CEP e endereço).",
    url="https://cadastro.secretaria.example/a2a",
    authentication=AgentAuthentication(schemes=["bearer"]),
    skills=[AgentSkill(
        id="find_client", name="Client Finder",
        description="Busca um cliente pelo nome e devolve CNPJ, CEP e endereço.",
        tags=["cliente", "cadastro"],
        examples=["Qual o endereço do cliente Alfa?"],
    )],
)

agenda_card = AgentCard(
    name="AgendaAgent",
    description="Propõe visitas a clientes (dia, horário e endereço), sem gravar na agenda.",
    url="https://agenda.secretaria.example/a2a",
    authentication=AgentAuthentication(schemes=["bearer"]),
    skills=[AgentSkill(
        id="propose_visit", name="Visit Proposer",
        description="Monta uma proposta de visita; pede o horário se faltar e consulta o cadastro.",
        tags=["agenda", "visita"],
        examples=["Agende uma visita ao cliente Alfa no dia 25."],
    )],
)


# ---------------------------------------------------------------------------
# 3) Handlers (o "corpo" de cada agente). Recebem o registro para a chamada lateral.
# ---------------------------------------------------------------------------
def cadastro_handler(task: A2ATask) -> A2ATask:
    task.transition("working", "CadastroAgent buscando o cliente.")
    if task.skill_id != "find_client":
        task.transition("failed", f"Skill desconhecida: {task.skill_id}.")
        return task
    nome = task.payload.get("cliente", "")
    if nome not in CLIENTES:
        task.result = {"erro": f"Cliente '{nome}' não cadastrado."}  # nada de endereço inventado
        task.transition("failed", f"Cliente '{nome}' não encontrado no cadastro.")
        return task
    task.result = {"cliente": nome, **CLIENTES[nome]}
    task.transition("completed", "Cliente encontrado.")
    return task


def criar_agenda_handler(registry: A2ADiscoveryRegistry):
    def agenda_handler(task: A2ATask) -> A2ATask:
        task.transition("working", "AgendaAgent analisando o pedido.")
        # 1. Clarificação multiturno: sem horário, pergunta em vez de inventar
        if not task.payload.get("horario"):
            task.clarification_prompt = (f"Para a visita ao cliente {task.payload['cliente']} no dia "
                                         f"{task.payload['dia']}, qual horário devo propor?")
            task.transition("input-required", "Falta parametro obrigatorio 'horario'.")
            return task
        task.clarification_prompt = None

        # 2. Comunicação lateral: a agenda descobre o cadastro pela tag e fala direto com ele
        par = registry.discover_by_tag("cliente")[0].name
        lateral = registry.send_task(A2ATask(sender="AgendaAgent", recipient=par, skill_id="find_client",
                                             payload={"cliente": task.payload["cliente"]}))
        if lateral.status != "completed":
            task.result = {"erro": lateral.result.get("erro") if lateral.result else "sem resposta",
                           "lateral_task_id": lateral.task_id}
            task.transition("failed", f"{par} não confirmou o cliente; visita não proposta.")
            return task

        task.result = {
            "proposta": {"cliente": lateral.result["cliente"], "dia": task.payload["dia"],
                         "horario": task.payload["horario"], "endereco": lateral.result["endereco"],
                         "cep": lateral.result["cep"]},
            "gravada": False,  # só proposta: confirmar e gravar fica para a Secretária/humano
            "lateral_task_id": lateral.task_id,
        }
        task.transition("completed", f"Proposta montada com endereço validado lateralmente com {par}.")
        return task
    return agenda_handler


def novo_registro() -> A2ADiscoveryRegistry:
    registry = A2ADiscoveryRegistry()
    registry.register(cadastro_card, cadastro_handler)
    registry.register(agenda_card, criar_agenda_handler(registry))
    return registry


# ---------------------------------------------------------------------------
# 4) Coordenadora (papel da Secretária)
# ---------------------------------------------------------------------------
def secretaria_coordenadora(cliente: str, dia: str, resposta_horario: str):
    registry = novo_registro()  # um registro por caso: cada trilha fica separada
    agenda_peer = registry.discover_by_tag("agenda")[0].name
    print(f"[Secretaria] Pedido da Ana: agende uma visita ao cliente {cliente} no dia {dia}.")

    # Envio inicial sem horário, de propósito
    task = registry.send_task(A2ATask(sender="Secretaria", recipient=agenda_peer, skill_id="propose_visit",
                                      payload={"cliente": cliente, "dia": dia}))
    if task.status == "input-required":
        print(f"[A2A Multi-turn] {agenda_peer} pediu clarificação: {task.clarification_prompt}")
        print(f"[Secretaria] Respondendo com horario='{resposta_horario}' e reenviando {task.task_id}...")
        task.payload["horario"] = resposta_horario
        task = registry.send_task(task)  # a MESMA tarefa (mesmo task_id)

    print("\n=== Trilha de Tarefas e Transições de Estado A2A ===")
    for t in registry.task_log:
        estados = " -> ".join([t.history[0].from_state] + [h.to_state for h in t.history])
        print(f"- {t.task_id} | {t.sender} -> {t.recipient} ({t.skill_id}) | {estados}")
    print("\nResultado:", task.status, task.result)
    return registry, task


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if "--cliente" in sys.argv:  # caso livre
        cliente = sys.argv[sys.argv.index("--cliente") + 1]
        horario = sys.argv[sys.argv.index("--horario") + 1] if "--horario" in sys.argv else "14h"
        secretaria_coordenadora(cliente, "25", horario)
        return

    print("=" * 70 + "\nCASO 1 · cliente Alfa\n" + "=" * 70)
    reg_a, t_a = secretaria_coordenadora("Alfa", "25", "14h")
    print("\n" + "=" * 70 + "\nCASO 2 · cliente Zeta (não existe)\n" + "=" * 70)
    reg_z, t_z = secretaria_coordenadora("Zeta", "25", "14h")

    estados_a = [h.to_state for h in t_a.history]
    lateral_a = next(t for t in reg_a.task_log if t.skill_id == "find_client")
    lateral_z = next(t for t in reg_z.task_log if t.skill_id == "find_client")
    verificacoes = [
        ("Alfa: a trilha tem 2 tarefas", len(reg_a.task_log) == 2),
        ("Alfa: agenda passa por input-required e volta a working",
         estados_a == ["working", "input-required", "working", "completed"]),
        ("Alfa: reenvio usa a mesma tarefa (1 task_id da agenda)",
         sum(t.skill_id == "propose_visit" for t in reg_a.task_log) == 1),
        ("Alfa: lateral vai de AgendaAgent para CadastroAgent",
         (lateral_a.sender, lateral_a.recipient) == ("AgendaAgent", "CadastroAgent")),
        ("Alfa: proposta com 14h e Av. Paulista, 1000, não gravada",
         t_a.result["proposta"]["horario"] == "14h"
         and t_a.result["proposta"]["endereco"] == "Av. Paulista, 1000" and t_a.result["gravada"] is False),
        ("Zeta: a trilha tem 2 tarefas", len(reg_z.task_log) == 2),
        ("Zeta: lateral termina em failed", lateral_z.status == "failed"),
        ("Zeta: agenda termina em failed sem endereço inventado",
         t_z.status == "failed" and "endereco" not in str(t_z.result) and "Paulista" not in str(t_z.result)),
    ]
    print("\nVerificações:")
    for nome, ok in verificacoes:
        print(f"  [{'OK' if ok else 'FALHOU'}] {nome}")
    sys.exit(0 if all(ok for _, ok in verificacoes) else 1)


if __name__ == "__main__":
    main()
