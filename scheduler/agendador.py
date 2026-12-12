"""Agendamento automático de rotinas com APScheduler.

- Jobs ficam persistidos no SQLite e são recarregados ao abrir o app
- Falhas nao derrubam o agendador (coalesce + max_instances + auditoria)
- Funciona com o app aberto (BackgroundScheduler) ou fechado
  (agendador_daemon.py registrado no Agendador de Tarefas do Windows)
"""

from __future__ import annotations

from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from database.db import Banco


def _executar_com_auditoria(rotina: str, funcao, banco: Banco):
    """Envolve a rotina registrando sucesso/erro na auditoria."""

    def wrapper():
        banco.registrar_execucao("agendamento", rotina, "iniciado", "")
        try:
            resultado = funcao()
            resumo = ""
            if isinstance(resultado, dict):
                resumo = resultado.get("status", "")
                etapas = ", ".join(f"{e['nome']}={e['status']}"
                                   for e in resultado.get("etapas", []))
                resumo = f"{resumo} ({etapas})" if etapas else resumo
            banco.registrar_execucao("agendamento", rotina, "concluido", resumo)
        except Exception as erro:  # o agendador nunca deve morrer
            banco.registrar_execucao("agendamento", rotina, "erro", str(erro))

    return wrapper


def _resolver_rotina(nome: str, banco: Banco | None = None):
    from workflows import rotinas
    funcao = rotinas.ROTINAS.get(nome)
    if funcao is None:
        # fluxos personalizados salvos na aba "Fluxos" (prefixo "fluxo:")
        from workflows import editor
        funcao = editor.resolver_rotina_customizada(nome, banco or Banco())
    if funcao is None:
        raise KeyError(f"Rotina desconhecida: {nome}")
    return funcao


class Agendador:
    """Gerencia e executa rotinas em horarios programados."""

    def __init__(self, banco: Banco | None = None):
        self.banco = banco or Banco()
        self._scheduler = self._novo_scheduler()
        self._precisa_recriar = False  # True apos shutdown (nao da pra reiniciar)

    def _novo_scheduler(self) -> BackgroundScheduler:
        return BackgroundScheduler(timezone="America/Sao_Paulo")

    @property
    def scheduler(self) -> BackgroundScheduler:
        return self._scheduler

    @property
    def rodando(self) -> bool:
        return self._scheduler.running

    # ---------- cadastro (SQLite) ----------

    def adicionar_diario(self, rotina: str, hora: int, minuto: int) -> None:
        """Cria/atualiza um job diario e o persiste no banco."""
        if not 0 <= hora < 24 or not 0 <= minuto < 60:
            raise ValueError("Horário inválido: use hora 0-23 e minuto 0-59")
        _resolver_rotina(rotina, self.banco)  # falha cedo se a rotina nao existe

        self.scheduler.add_job(
            _executar_com_auditoria(rotina, _resolver_rotina(rotina, self.banco),
                                    self.banco),
            CronTrigger(hour=hora, minute=minuto,
                        timezone="America/Sao_Paulo"),
            id=rotina,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
        self.banco.salvar_agendamento(rotina, hora, minuto, ativo=True)
        self.banco.registrar_execucao(
            "agendamento", "adicionar", "ok",
            f"{rotina} diariamente às {hora:02d}:{minuto:02d}")

    def remover(self, rotina: str) -> None:
        if self.scheduler.get_job(rotina):
            self.scheduler.remove_job(rotina)
        self.banco.remover_agendamento(rotina)
        self.banco.registrar_execucao("agendamento", "remover", "ok", rotina)

    def agendar_apos(self, segundos: float, rotina: str) -> None:
        """Execucao unica daqui a N segundos (util para testes/ajustes)."""
        self.scheduler.add_job(
            _executar_com_auditoria(rotina, _resolver_rotina(rotina, self.banco),
                                    self.banco),
            "date",
            run_date=datetime.now().astimezone() + timedelta(seconds=segundos),
            id=f"{rotina}_avulso",
            replace_existing=True,
            misfire_grace_time=60,
        )

    def adicionar_intervalo(self, rotina: str, minutos: int) -> None:
        """Job recorrente (monitor de pasta/e-mail) — persistido no banco."""
        if minutos < 1:
            raise ValueError("Intervalo mínimo: 1 minuto")
        _resolver_rotina(rotina, self.banco)
        self.scheduler.add_job(
            _executar_com_auditoria(rotina, _resolver_rotina(rotina, self.banco),
                                    self.banco),
            "interval", minutes=minutos,
            id=rotina,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=300,
        )
        self.banco.salvar_agendamento(rotina, 0, 0, ativo=True,
                                      tipo="intervalo", intervalo_min=minutos)
        self.banco.registrar_execucao(
            "agendamento", "adicionar_intervalo", "ok",
            f"{rotina} a cada {minutos} min")

    def esta_ativo(self, rotina: str) -> bool:
        return self.scheduler.get_job(rotina) is not None

    def carregar_do_banco(self) -> int:
        """Recria os jobs a partir do SQLite. Retorna quantos carregou."""
        total = 0
        for registro in self.banco.listar_agendamentos():
            if not registro["ativo"]:
                continue
            nome = registro["rotina"]
            try:
                funcao = _resolver_rotina(nome, self.banco)
            except KeyError:
                # ex.: fluxo personalizado apagado — não derruba a carga
                self.banco.registrar_execucao(
                    "agendamento", "ignorar_rotina", "erro",
                    f"inexistente: {nome}")
                continue
            if registro.get("tipo") == "intervalo":
                gatilho = ("interval",
                           {"minutes": max(1, registro.get("intervalo_min") or 1)})
            else:
                gatilho = ("cron",
                           {"hour": registro["hora"],
                            "minute": registro["minuto"],
                            "timezone": "America/Sao_Paulo"})
            self.scheduler.add_job(
                _executar_com_auditoria(nome, funcao, self.banco),
                gatilho[0],
                **gatilho[1],
                id=nome,
                replace_existing=True,
                max_instances=1,
                coalesce=True,
                misfire_grace_time=3600,
            )
            total += 1
        self.banco.registrar_execucao("agendamento", "carregar", "ok",
                                      f"{total} rotina(s) agendada(s)")
        return total

    def listar_jobs(self) -> list[dict]:
        # jobs ainda nao ativados podem nao ter next_run_time definido
        def proxima_chave(job):
            momento = getattr(job, "next_run_time", None)
            return momento.timestamp() if momento else float("inf")

        jobs = []
        for job in sorted(self._scheduler.get_jobs(), key=proxima_chave):
            momento = getattr(job, "next_run_time", None)
            jobs.append({
                "id": job.id,
                "proxima": (momento.strftime("%d/%m/%Y %H:%M") if momento
                            else "aguardando ativação"),
            })
        return jobs

    # ---------- ciclo de vida ----------

    def iniciar(self) -> None:
        """Inicia o scheduler (recriando-o se necessario apos parar)."""
        if self._scheduler.running:
            return
        if self._precisa_recriar:
            self._scheduler = self._novo_scheduler()
            self.carregar_do_banco()
            self._precisa_recriar = False
        self._scheduler.start()
        self.banco.registrar_execucao("agendamento", "iniciar", "ok",
                                      datetime.now().isoformat(timespec="seconds"))

    def parar(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            self._precisa_recriar = True
            self.banco.registrar_execucao("agendamento", "parar", "ok", "")

    def reiniciar(self) -> None:
        """Para e volta a rodar - usado apos alterar os jobs."""
        estava_rodando = self._scheduler.running
        if estava_rodando:
            self.parar()
        if estava_rodando:
            self.iniciar()
