"""LLM da conversa (Claude) ajustado para voz.

O plugin oficial do LiveKit não envia o parâmetro `thinking`. No Claude Haiku 5.5 o
raciocínio vem ligado por padrão, o que atrasa a primeira palavra. Aqui o pedido sai
sempre com o raciocínio desligado (aceito com esforço `high` ou menor).
"""

from typing import Any

from livekit.agents import DEFAULT_API_CONNECT_OPTIONS, NOT_GIVEN, APIConnectOptions, NotGivenOr
from livekit.agents.llm import ChatContext, Tool, ToolChoice
from livekit.agents.utils import is_given
from livekit.plugins import anthropic

THINKING_DISABLED = {"type": "disabled"}


class VoiceClaudeLLM(anthropic.LLM):
    def chat(
        self,
        *,
        chat_ctx: ChatContext,
        tools: list[Tool] | None = None,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
        parallel_tool_calls: NotGivenOr[bool] = NOT_GIVEN,
        tool_choice: NotGivenOr[ToolChoice] = NOT_GIVEN,
        extra_kwargs: NotGivenOr[dict[str, Any]] = NOT_GIVEN,
    ) -> anthropic.LLMStream:
        extra = dict(extra_kwargs) if is_given(extra_kwargs) else {}
        extra.setdefault("thinking", THINKING_DISABLED)
        return super().chat(
            chat_ctx=chat_ctx,
            tools=tools,
            conn_options=conn_options,
            parallel_tool_calls=parallel_tool_calls,
            tool_choice=tool_choice,
            extra_kwargs=extra,
        )
