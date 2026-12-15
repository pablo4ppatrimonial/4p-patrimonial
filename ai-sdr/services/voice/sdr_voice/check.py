"""Confere a configuração do worker sem fazer ligação.

    python -m sdr_voice.check

Diz quais variáveis faltam e quantos números estão autorizados. Não imprime chaves.
"""

import sys

from pydantic import ValidationError

from sdr_voice.config import MissingSettingsError, VoiceSettings


def main() -> int:
    try:
        settings = VoiceSettings()
    except ValidationError as exc:
        for error in exc.errors():
            print(f"erro: {error['msg']}", file=sys.stderr)
        return 2
    try:
        settings.require_worker()
    except MissingSettingsError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    allowed = len(settings.voice_test_allowed_numbers)
    print(
        f"ok: TTS={settings.voice_tts_provider}, LLM={settings.voice_llm_model}, "
        f"STT={settings.deepgram_model}/{settings.deepgram_language}, "
        f"números autorizados={allowed}"
    )
    if allowed == 0:
        print("aviso: VOICE_TEST_ALLOWED_NUMBERS vazio; nenhuma ligação sairá", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
