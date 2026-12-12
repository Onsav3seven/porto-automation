"""Configuração de pastas e parâmetros do Porto Automations AI.

Nenhum dado sensível fica neste arquivo. Credenciais de IA são
guardadas no cofre de senhas do sistema operacional (keyring).
"""

from __future__ import annotations

import os
from pathlib import Path

# Raiz de trabalho. Pode ser sobrescrita com a variável PORTO_BASE_DIR.
BASE_DIR = Path(os.environ.get("PORTO_BASE_DIR", Path.home() / "PortoAutomations"))

ENTRADA = BASE_DIR / "entrada"          # documentos novos (ou pasta monitorada)
PROCESSADOS = BASE_DIR / "processados"  # documentos já lançados
PENDENTES = BASE_DIR / "pendentes"      # documentos com dados inconsistentes
RELATORIOS = BASE_DIR / "relatorios"    # Excel e PDF gerados
ARQUIVOS = BASE_DIR / "arquivos"        # organização por tipo/empresa/data
BANCO = BASE_DIR / "porto.db"           # SQLite: histórico e auditoria

APP_NOME = "PortoAutomations"
APP_VERSAO = "1.2.0"


def garantir_pastas() -> None:
    """Cria as pastas de trabalho se ainda não existirem."""
    for pasta in (BASE_DIR, ENTRADA, PROCESSADOS, PENDENTES, RELATORIOS, ARQUIVOS):
        pasta.mkdir(parents=True, exist_ok=True)
