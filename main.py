"""Porto Automations AI — ponto de entrada do aplicativo.

Argumentos:
  (nenhum)      abre a interface gráfica
  --agendador   executa as rotinas agendadas sem interface
                (usado pelo Agendador de Tarefas do Windows)
"""

import sys


def main() -> None:
    if "--agendador" in sys.argv or "-a" in sys.argv:
        from agendador_daemon import main as rodar_agendador
        rodar_agendador()
    else:
        from interface.app import main as rodar_interface
        rodar_interface()


if __name__ == "__main__":
    main()
