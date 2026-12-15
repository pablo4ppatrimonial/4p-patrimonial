"""Confere a configuração do worker sem fazer ligação.

    python -m sdr_voice.check

Diz quais variáveis faltam, quantos números estão autorizados e se o roteiro SPIN
(VOICE_SPIN_SCRIPT_FILE) é válido. Não imprime chaves.
"""

import sys

from pydantic import ValidationError

from sdr_voice.config import MissingSettingsError, VoiceSettings
from sdr_voice.spin_agent import ScriptFileError, load_script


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
    script = "nenhum (agente de teste)"
    if settings.voice_spin_script_file is not None:
        try:
            loaded = load_script(settings.voice_spin_script_file)
        except ScriptFileError as exc:
            print(f"erro: {exc}", file=sys.stderr)
            return 2
        script = f"{loaded.name!r} da empresa {settings.voice_company_name!r}"
    allowed = len(settings.voice_test_allowed_numbers)
    print(
        f"ok: TTS={settings.voice_tts_provider}, LLM={settings.voice_llm_model}, "
        f"STT={settings.deepgram_model}/{settings.deepgram_language}, "
        f"números autorizados={allowed}, roteiro SPIN={script}"
    )
    if allowed == 0:
        print("aviso: VOICE_TEST_ALLOWED_NUMBERS vazio; nenhuma ligação sairá", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
