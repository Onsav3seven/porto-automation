"""Cofre de credenciais no sistema operacional (Windows Credential Manager)."""

from __future__ import annotations

import keyring

SERVICO = "PortoAutomationsAI"


def salvar_chave(provedor: str, chave: str) -> None:
    keyring.set_password(SERVICO, provedor, chave.strip())


def obter_chave(provedor: str) -> str | None:
    try:
        return keyring.get_password(SERVICO, provedor)
    except Exception:
        return None


def apagar_chave(provedor: str) -> None:
    try:
        keyring.delete_password(SERVICO, provedor)
    except Exception:
        pass
