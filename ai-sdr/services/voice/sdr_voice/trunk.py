"""Cria e lista troncos SIP de saída no LiveKit.

    python -m sdr_voice.trunk create   # usa SIP_TRUNK_* do ambiente; imprime o ID do tronco
    python -m sdr_voice.trunk list

A senha do tronco nunca é impressa. Guarde o ID retornado em
LIVEKIT_SIP_OUTBOUND_TRUNK_ID. Passo a passo da Twilio em docs/voz.md.
"""

import argparse
import asyncio
import json
import re
import sys

from livekit import api

from sdr_core.phone import InvalidPhoneError, normalize_phone
from sdr_voice.config import MissingSettingsError, VoiceSettings, get_settings

TRUNK_NAME = "ai-sdr-saida"
_HOST = re.compile(r"^[A-Za-z0-9.-]+(:[0-9]{1,5})?$")


def build_trunk_request(settings: VoiceSettings) -> api.CreateSIPOutboundTrunkRequest:
    assert settings.sip_trunk_number and settings.sip_trunk_password is not None
    number = normalize_phone(settings.sip_trunk_number).e164
    address = (settings.sip_trunk_address or "").strip()
    if not _HOST.fullmatch(address):
        raise ValueError(
            "SIP_TRUNK_ADDRESS deve ser só o host de terminação, ex.: meu-tronco.pstn.twilio.com"
        )
    return api.CreateSIPOutboundTrunkRequest(
        trunk=api.SIPOutboundTrunkInfo(
            name=TRUNK_NAME,
            address=address,
            numbers=[number],
            auth_username=settings.sip_trunk_username or "",
            auth_password=settings.sip_trunk_password.get_secret_value(),
            destination_country="BR",
        )
    )


def _client(settings: VoiceSettings) -> api.LiveKitAPI:
    assert settings.livekit_api_secret is not None
    return api.LiveKitAPI(
        settings.livekit_url,
        settings.livekit_api_key,
        settings.livekit_api_secret.get_secret_value(),
    )


async def _create(settings: VoiceSettings) -> int:
    settings.require_trunk()
    request = build_trunk_request(settings)
    async with _client(settings) as lk:
        trunk = await lk.sip.create_outbound_trunk(request)
    print(json.dumps({"sip_trunk_id": trunk.sip_trunk_id, "address": trunk.address}))
    print(
        f"Defina LIVEKIT_SIP_OUTBOUND_TRUNK_ID={trunk.sip_trunk_id} no .env.",
        file=sys.stderr,
    )
    return 0


async def _list(settings: VoiceSettings) -> int:
    settings.require_livekit()
    async with _client(settings) as lk:
        result = await lk.sip.list_outbound_trunk(api.ListSIPOutboundTrunkRequest())
    rows = [
        {"sip_trunk_id": t.sip_trunk_id, "name": t.name, "address": t.address} for t in result.items
    ]
    print(json.dumps(rows, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sdr_voice.trunk")
    parser.add_argument("command", choices=["create", "list"])
    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        if args.command == "create":
            return asyncio.run(_create(settings))
        return asyncio.run(_list(settings))
    except MissingSettingsError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    except (ValueError, InvalidPhoneError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    except api.TwirpError as exc:
        print(f"erro do LiveKit: {exc.code}: {exc.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
