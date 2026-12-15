"""Pede uma ligação de teste real para um telefone autorizado.

    python -m sdr_voice.dial +5511999999999

Só disca para números em VOICE_TEST_ALLOWED_NUMBERS, dentro do horário permitido
(dias úteis 09:00–20:00 e sábado 10:00–14:00 no fuso do DDD, sem feriados).
O worker precisa estar rodando (`make voice-worker`): este comando cria o job,
e o worker disca e conversa.
Uma ligação atendida gera custo real na operadora e nos provedores de IA.
"""

import argparse
import asyncio
import json
import sys

from livekit import api

from sdr_voice.config import MissingSettingsError, VoiceSettings, get_settings
from sdr_voice.dialing import (
    DialNotAllowedError,
    authorize,
    build_dispatch_request,
    ensure_compliant,
)


async def _dispatch(phone: str, settings: VoiceSettings) -> int:
    settings.require_dialing()
    target = authorize(phone, settings)
    ensure_compliant(target)
    assert settings.livekit_api_secret is not None
    async with api.LiveKitAPI(
        settings.livekit_url,
        settings.livekit_api_key,
        settings.livekit_api_secret.get_secret_value(),
    ) as lk:
        dispatch = await lk.agent_dispatch.create_dispatch(build_dispatch_request(target, settings))
    print(
        json.dumps(
            {
                "call_ref": target.call_ref,
                "room": target.room_name,
                "to": target.masked_phone,
                "dispatch_id": dispatch.id,
            }
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sdr_voice.dial")
    parser.add_argument("phone", help="telefone de destino; precisa estar na lista autorizada")
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_dispatch(args.phone, get_settings()))
    except (MissingSettingsError, DialNotAllowedError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    except api.TwirpError as exc:
        print(f"erro do LiveKit: {exc.code}: {exc.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
