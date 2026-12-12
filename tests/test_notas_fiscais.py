"""Testes do módulo de notas fiscais: extração, validação e deduplicação."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from database.db import Banco            # noqa: E402
from modules import notas_fiscais        # noqa: E402
from scripts.gerar_notas_exemplo import gerar  # noqa: E402


@pytest.fixture()
def pasta_notas(tmp_path: Path) -> Path:
    destino = tmp_path / "notas"
    gerar(destino)
    return destino


@pytest.fixture()
def banco(tmp_path: Path) -> Banco:
    return Banco(tmp_path / "teste.db")


def test_ler_nota_extrai_campos(pasta_notas: Path):
    xml = pasta_notas / "nfe_000001_12345678000195.xml"
    nota = notas_fiscais.ler_nota(xml)
    assert nota["Numero"] == "000001"
    assert nota["CNPJ"] == "12345678000195"
    assert nota["Emitente"] == "ALFA DISTRIBUIDORA SA"
    assert float(nota["Valor"]) == pytest.approx(7000.00)


def test_xml_invalido_levanta_erro(tmp_path: Path):
    invalido = tmp_path / "ruim.xml"
    invalido.write_text("<raiz><outro_elemento/></raiz>", encoding="utf-8")
    with pytest.raises(ValueError, match="NF-e válida"):
        notas_fiscais.ler_nota(invalido)


def test_validar_nota_detecta_problemas():
    nota = {"Numero": "", "CNPJ": "12345", "Valor": "0", "Data": ""}
    problemas = notas_fiscais.validar_nota(nota)
    assert len(problemas) == 4


def test_processar_notas_gera_planilha_e_pendentes(pasta_notas: Path,
                                                   tmp_path: Path,
                                                   banco: Banco):
    destino = tmp_path / "saida" / "notas.xlsx"
    df = notas_fiscais.processar_notas(pasta_notas, destino, banco)

    assert len(df) == 10
    assert destino.exists()
    assert (df["Status"] == "ok").sum() == 8
    assert (df["Status"] != "ok").sum() == 2

    relido = pd.read_excel(destino)
    assert len(relido) == 10


def test_duplicatas_sao_ignoradas(pasta_notas: Path, tmp_path: Path,
                                  banco: Banco):
    destino = tmp_path / "notas.xlsx"
    notas_fiscais.processar_notas(pasta_notas, destino, banco)
    segunda = notas_fiscais.processar_notas(pasta_notas, destino, banco)

    assert segunda.empty, "segunda execução não deve relançar as mesmas notas"
