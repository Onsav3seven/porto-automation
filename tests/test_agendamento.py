"""Testes do agendamento (etapa 6): persistência, execução e auditoria."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from database.db import Banco                  # noqa: E402
from scheduler.agendador import Agendador       # noqa: E402
from workflows import rotinas                  # noqa: E402


@pytest.fixture()
def banco(tmp_path: Path) -> Banco:
    return Banco(tmp_path / "agenda.db")


@pytest.fixture()
def agendador(banco: Banco) -> Agendador:
    return Agendador(banco)


# ---------- cadastro e persistência ----------

def test_adicionar_agenda_e_persiste(agendador: Agendador, banco: Banco):
    agendador.adicionar_diario("notas_fiscais_diario", 18, 30)

    registros = banco.listar_agendamentos()
    assert len(registros) == 1
    assert registros[0]["hora"] == 18
    assert registros[0]["minuto"] == 30
    assert registros[0]["ativo"] == 1

    jobs = agendador.listar_jobs()
    assert jobs[0]["id"] == "notas_fiscais_diario"


def test_horario_invalido_rejeitado(agendador: Agendador):
    with pytest.raises(ValueError, match="hora 0-23"):
        agendador.adicionar_diario("notas_fiscais_diario", 25, 0)
    with pytest.raises(ValueError, match="minuto 0-59"):
        agendador.adicionar_diario("notas_fiscais_diario", 10, 61)


def test_rotina_desconhecida_rejeitada(agendador: Agendador, banco: Banco):
    with pytest.raises(KeyError, match="desconhecida"):
        agendador.adicionar_diario("nao_existe", 10, 0)
    assert banco.listar_agendamentos() == []


def test_reagendar_substitui(agendador: Agendador, banco: Banco):
    agendador.adicionar_diario("notas_fiscais_diario", 18, 0)
    agendador.adicionar_diario("notas_fiscais_diario", 20, 15)

    registros = banco.listar_agendamentos()
    assert len(registros) == 1
    assert (registros[0]["hora"], registros[0]["minuto"]) == (20, 15)


def test_remover(agendador: Agendador, banco: Banco):
    agendador.adicionar_diario("notas_fiscais_diario", 18, 0)
    agendador.remover("notas_fiscais_diario")

    assert banco.listar_agendamentos() == []
    assert agendador.listar_jobs() == []


def test_carregar_do_banco_em_nova_instancia(banco: Banco):
    primeiro = Agendador(banco)
    primeiro.adicionar_diario("notas_fiscais_diario", 7, 45)
    primeiro.adicionar_diario("notas_fiscais_diario", 7, 45)  # duplicado

    segundo = Agendador(banco)
    total = segundo.carregar_do_banco()
    assert total == 1
    assert segundo.listar_jobs()[0]["id"] == "notas_fiscais_diario"


# ---------- execução real ----------

def test_execucao_agendada_roda_e_registra(agendador: Agendador,
                                           banco: Banco, monkeypatch):
    executado = {"valor": False}

    def rotina_falsa():
        executado["valor"] = True
        return {"status": "concluido", "etapas": []}

    monkeypatch.setitem(rotinas.ROTINAS, "teste_rapido", rotina_falsa)

    agendador.adicionar_diario("teste_rapido", 3, 30)  # agendado
    agendador.agendar_apos(0.5, "teste_rapido")        # execução imediata
    agendador.iniciar()
    try:
        prazo = time.time() + 8
        while not executado["valor"] and time.time() < prazo:
            time.sleep(0.1)
    finally:
        agendador.parar()

    assert executado["valor"], "rotina agendada não executou"
    auditoria = banco.listar_execucoes(20)
    assert any(e["acao"] == "teste_rapido" and e["status"] == "concluido"
               for e in auditoria)


def test_erro_na_rotina_nao_derruba_o_agendador(agendador: Agendador,
                                                banco: Banco, monkeypatch):
    def rotina_quebrada():
        raise RuntimeError("falhou de proposito")

    monkeypatch.setitem(rotinas.ROTINAS, "teste_erro", rotina_quebrada)
    agendador.agendar_apos(0.3, "teste_erro")
    agendador.iniciar()
    try:
        time.sleep(2)
        assert agendador.rodando, "agendador morreu com o erro da rotina"
    finally:
        agendador.parar()

    auditoria = banco.listar_execucoes(20)
    assert any(e["acao"] == "teste_erro" and e["status"] == "erro"
               and "falhou" in (e["detalhe"] or "")
               for e in auditoria)


def test_parar_e_reiniciar(agendador: Agendador, banco: Banco):
    agendador.adicionar_diario("notas_fiscais_diario", 18, 0)
    agendador.iniciar()
    assert agendador.rodando

    agendador.parar()
    assert not agendador.rodando

    agendador.iniciar()          # recria o scheduler e recarrega do banco
    assert agendador.rodando
    assert agendador.listar_jobs()[0]["id"] == "notas_fiscais_diario"
    agendador.parar()
