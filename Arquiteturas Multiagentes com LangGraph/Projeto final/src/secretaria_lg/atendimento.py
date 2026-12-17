"""Porta única de uso do grafo (terminal, API e testes) com a regra de double-texting.

Estratégia escolhida: ENFILEIRAR.
- Duas mensagens na mesma thread: a segunda espera a primeira terminar, na ordem de chegada. Nenhuma se perde, e
  duas gravações nunca correm juntas. Threads diferentes não se esperam.
- Mensagem nova com uma proposta esperando decisão: não entra na fila nem apaga a proposta; a pessoa é lembrada de
  decidir antes. (Um invoke novo numa thread pausada descartaria a pausa em silêncio.)
Custo aceito: se a segunda for uma correção ("não, às 15h"), a primeira roda à toa. Como nada é gravado sem
aprovação, o erro não chega ao banco.
"""

import threading
from collections import deque
from contextlib import contextmanager
from typing import Iterator

from .secretaria import decidir, entrada_do_usuario, transmitir


class FilaPorThread:
    """Trava por thread_id com ordem de chegada (threading.Lock não garante a ordem)."""

    def __init__(self):
        self._cond = threading.Condition()
        self._filas: dict[str, deque] = {}

    @contextmanager
    def vez(self, thread_id: str) -> Iterator[int]:
        """Espera a vez e entrega quantos pedidos havia na frente."""
        senha = object()
        with self._cond:
            fila = self._filas.setdefault(thread_id, deque())
            na_frente = len(fila)
            fila.append(senha)
            self._cond.wait_for(lambda: fila[0] is senha)
        try:
            yield na_frente
        finally:
            with self._cond:
                fila.popleft()
                if not fila:
                    self._filas.pop(thread_id, None)
                self._cond.notify_all()


class Atendimento:
    def __init__(self, grafo):
        self.grafo, self.fila = grafo, FilaPorThread()

    def _aguardando_decisao(self, cfg: dict) -> dict | None:
        estado = self.grafo.get_state(cfg)
        return estado.interrupts[0].value if estado.next and estado.interrupts else None

    def perguntar(self, texto: str, cfg: dict) -> Iterator[dict]:
        with self.fila.vez(cfg["configurable"]["thread_id"]) as na_frente:
            if na_frente:
                yield {"progresso": f"Pedido enfileirado: {na_frente} na frente."}
            pendente = self._aguardando_decisao(cfg)
            if pendente:
                yield {"aprovacao": {**pendente, "pergunta": "Antes do novo pedido, decida a proposta que está "
                                                             "esperando: aprovar, editar ou rejeitar?"}}
                return
            yield from transmitir(self.grafo, entrada_do_usuario(texto), cfg)

    def decidir(self, cfg: dict, acao: str, **campos) -> Iterator[dict]:
        with self.fila.vez(cfg["configurable"]["thread_id"]):
            if not self._aguardando_decisao(cfg):
                yield {"resposta": {"texto": "Não há proposta esperando decisão nesta conversa.", "fontes": [],
                                    "agentes": [], "gravados": [], "avisos": [], "auditoria": "não se aplica",
                                    "precisa_humano": False}}
                return
            yield from transmitir(self.grafo, decidir(acao, **campos), cfg)
