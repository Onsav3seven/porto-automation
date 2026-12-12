"""Testes da validação das respostas de IA e do motor de fluxos."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from ai.base import NotaExtraida, extrair_json          # noqa: E402
from database.db import Banco                           # noqa: E402
from workflows.motor import Etapa, Fluxo                # noqa: E402


def test_extrair_json_puro():
    assert extrair_json('{"valor": 10}') == {"valor": 10}


def test_extrair_json_em_markdown():
    resposta = '```json\n{"numero": "123"}\n```'
    assert extrair_json(resposta) == {"numero": "123"}


def test_extrair_json_embutido_em_texto():
    resposta = 'Claro! Aqui está: {"valor": 5.5} — espero que ajude.'
    assert extrair_json(resposta) == {"valor": 5.5}


def test_extrair_json_invalido():
    with pytest.raises(ValueError, match="JSON"):
        extrair_json("não sou json")


def test_nota_extraida_valida():
    nota = NotaExtraida(cnpj="12.345.678/0001-95", valor=10.5, confianca=0.9)
    assert nota.cnpj == "12345678000195"


def test_nota_extraida_rejeita_cnpj_curto():
    with pytest.raises(Exception):
        NotaExtraida(cnpj="12345")


def test_fluxo_executa_em_ordem(tmp_path: Path):
    banco = Banco(tmp_path / "fluxo.db")
    fluxo = Fluxo(nome="teste", banco=banco, etapas=[
        Etapa("dobrar", lambda x: x * 2),
        Etapa("somar_um", lambda x: x + 1),
    ])
    resultado = fluxo.executar(10)
    assert resultado["status"] == "concluido"
    assert [e["status"] for e in resultado["etapas"]] == ["ok", "ok"]


def test_fluxo_interrompe_na_etapa_critica(tmp_path: Path):
    banco = Banco(tmp_path / "fluxo.db")

    def quebrar(_):
        raise RuntimeError("falhou de propósito")

    fluxo = Fluxo(nome="teste", banco=banco, etapas=[
        Etapa("ok_antes", lambda x: x),
        Etapa("quebra", quebrar),
        Etapa("nao_deve_rodar", lambda x: x),
    ])
    resultado = fluxo.executar(None)
    assert resultado["status"] == "interrompido"
    assert len(resultado["etapas"]) == 2


def test_fluxo_pula_etapa_sem_condicao(tmp_path: Path):
    banco = Banco(tmp_path / "fluxo.db")
    fluxo = Fluxo(nome="teste", banco=banco, etapas=[
        Etapa("pulada", lambda x: 999, condicao=lambda x: False),
    ])
    resultado = fluxo.executar(1)
    assert resultado["etapas"][0]["status"] == "pulada"
