"""Executa as rotinas agendadas com a interface fechada.

Formas de usar:
1. Automática (recomendado): a interface tem o botão
   "Registrar no Agendador do Windows", que cria a tarefa apontando
   para este script (ou para PortoAutomations.exe --agendador).
2. Manual:  .venv\\Scripts\\python.exe agendador_daemon.py

O computador precisa estar ligado (ou a tarefa configurada para
acordar a máquina). Ctrl+C encerra.
"""

from __future__ import annotations

import time

import config
from scheduler.agendador import Agendador
from workflows.rotinas import ROTINAS


def main() -> None:
    config.garantir_pastas()
    agendador = Agendador()
    total = agendador.carregar_do_banco()

    if total == 0:
        # Nada configurado ainda: usa o padrão (todo dia às 18:00).
        padrao = "notas_fiscais_diario"
        if padrao in ROTINAS:
            agendador.adicionar_diario(padrao, 18, 0)
            total = 1

    agendador.iniciar()
    print(f"Agendador ativo — {total} rotina(s). Ctrl+C para encerrar.")
    try:
        while True:
            time.sleep(60)
    except (KeyboardInterrupt, SystemExit):
        agendador.parar()
        print("Encerrado.")


if __name__ == "__main__":
    main()
