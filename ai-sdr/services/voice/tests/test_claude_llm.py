from livekit.agents.llm import ChatContext
from livekit.plugins import anthropic

from sdr_voice.claude_llm import THINKING_DISABLED, VoiceClaudeLLM


def _capture(monkeypatch) -> dict:
    seen: dict = {}

    def fake_chat(self, **kwargs):
        seen.update(kwargs)
        return "stream"

    monkeypatch.setattr(anthropic.LLM, "chat", fake_chat)
    return seen


def test_raciocinio_vai_desligado(monkeypatch):
    seen = _capture(monkeypatch)
    llm = VoiceClaudeLLM(api_key="x", model="claude-haiku-5-5", effort="low")
    assert llm.chat(chat_ctx=ChatContext.empty()) == "stream"
    assert seen["extra_kwargs"]["thinking"] == THINKING_DISABLED


def test_nao_sobrescreve_thinking_explicito(monkeypatch):
    seen = _capture(monkeypatch)
    llm = VoiceClaudeLLM(api_key="x", model="claude-haiku-5-5")
    llm.chat(chat_ctx=ChatContext.empty(), extra_kwargs={"thinking": {"type": "adaptive"}})
    assert seen["extra_kwargs"]["thinking"] == {"type": "adaptive"}
