"""Registro da rotina no Agendador de Tarefas do Windows.

Permite executar as rotinas com o aplicativo FECHADO. A tarefa roda:
- com o app instalado:  PortoAutomations.exe --agendador
- em desenvolvimento:   .venv\\Scripts\\python.exe agendador_daemon.py

O usuário precisa estar logado; o computador deve estar ligado (ou a
tarefa configurada para acordar a máquina — ajuste avançado no
Agendador de Tarefas do Windows).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

NOME_TAREFA = "PortoAutomations - Rotinas"


def _comando_programa() -> str:
    """Comando que executa as rotinas sem interface."""
    if getattr(sys, "frozen", False):          # aplicativo instalado (.exe)
        return f'"{sys.executable}" --agendador'
    raiz = Path(__file__).resolve().parents[1]
    return f'"{sys.executable}" "{raiz / "agendador_daemon.py"}"'


def _decodificar(brutos: bytes) -> str:
    """schtasks usa a página de código do console (não UTF-8)."""
    for codificacao in ("utf-8", "cp850", "cp1252"):
        try:
            return brutos.decode(codificacao)
        except UnicodeDecodeError:
            continue
    return brutos.decode("utf-8", errors="replace")


def _executar(argumentos: list[str]) -> tuple[bool, str]:
    try:
        processo = subprocess.run(
            ["schtasks", *argumentos],
            capture_output=True, timeout=60,
        )
    except Exception as erro:
        return False, str(erro)
    saida = _decodificar(processo.stdout or b"") or _decodificar(
        processo.stderr or b"")
    return processo.returncode == 0, saida.strip()


def registrar(hora: int, minuto: int) -> tuple[bool, str]:
    """Cria (ou atualiza) a tarefa diária no Agendador do Windows."""
    ok, saida = _executar([
        "/Create", "/F",
        "/TN", NOME_TAREFA,
        "/TR", _comando_programa(),
        "/SC", "DAILY",
        "/ST", f"{hora:02d}:{minuto:02d}",
    ])
    return ok, saida or ("Tarefa criada" if ok else "Falha ao criar tarefa")


def desregistrar() -> tuple[bool, str]:
    # se nao existe, ja esta como queremos
    if not situacao()["existe"]:
        return True, "Tarefa ja nao existia"
    ok, saida = _executar(["/Delete", "/F", "/TN", NOME_TAREFA])
    return ok, saida or ("Tarefa removida" if ok else "Falha ao remover")


def situacao() -> dict:
    """Consulta a tarefa: existe, ativa e próxima execução."""
    ok, saida = _executar(["/Query", "/TN", NOME_TAREFA, "/FO", "LIST", "/V"])
    ativa = ok and "Disabled" not in saida and "Desabilitada" not in saida
    proxima = ""
    for linha in saida.splitlines():
        baixo = linha.lower()
        if "próxima execu" in baixo or "next run" in baixo:
            proxima = linha.split(":", 1)[-1].strip()
            break
    return {"existe": ok, "ativa": ativa, "proxima": proxima}


def executar_agora() -> tuple[bool, str]:
    """Dispara a tarefa imediatamente (teste manual)."""
    return _executar(["/Run", "/TN", NOME_TAREFA])
