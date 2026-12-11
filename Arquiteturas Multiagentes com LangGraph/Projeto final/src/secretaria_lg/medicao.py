"""Medidor de chamadas ao LLM e tokens (callback), para comparar arquiteturas."""

from langchain_core.callbacks import BaseCallbackHandler


class Medidor(BaseCallbackHandler):
    def __init__(self):
        self.chamadas_llm = 0
        self.tokens_entrada = 0
        self.tokens_saida = 0

    def on_chat_model_start(self, serialized, messages, **kwargs):  # noqa: ARG002
        self.chamadas_llm += 1

    def on_llm_end(self, response, **kwargs):  # noqa: ARG002
        for geracoes in response.generations:
            for g in geracoes:
                uso = getattr(getattr(g, "message", None), "usage_metadata", None) or {}
                self.tokens_entrada += uso.get("input_tokens", 0)
                self.tokens_saida += uso.get("output_tokens", 0)

    @property
    def tokens(self) -> int:
        return self.tokens_entrada + self.tokens_saida
