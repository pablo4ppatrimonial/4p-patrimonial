"""Gera a chave mestra de segredos no .env local, se ainda não houver.

Uso: `uv run python infra/scripts/ensure_master_key.py [.env]` (chamado por `make setup`).
Nunca sobrescreve uma chave existente: perder a chave = perder os segredos.
Não imprime a chave.
"""

import base64
import os
import sys
from pathlib import Path

NAME = "SECRETS_MASTER_KEYS"


def main() -> None:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else ".env")
    lines = path.read_text().splitlines() if path.exists() else []
    current = [line for line in lines if line.startswith(f"{NAME}=")]
    if current and current[-1].split("=", 1)[1].strip():
        print(f"{NAME} já definida em {path}; nada a fazer.")
        return
    value = f"{NAME}=1:{base64.b64encode(os.urandom(32)).decode()}"
    lines = [value if line.startswith(f"{NAME}=") else line for line in lines]
    if not current:
        lines.append(value)
    path.write_text("\n".join(lines) + "\n")
    path.chmod(0o600)
    print(f"{NAME} gerada em {path} (versão 1). Guarde-a: sem ela os segredos não abrem.")


if __name__ == "__main__":
    main()
