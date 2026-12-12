"""Testes da integração com IA (etapa 5): autorização, limite e fallback."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from ai import analisador                              # noqa: E402
from database.db import Banco                          # noqa: E402
from modules import notas_fiscais                      # noqa: E402
from scripts.gerar_notas_exemplo import gerar          # noqa: E402


class FalsoAdaptador:
    """Simula um provedor de IA sem rede nem custo."""

    modelo = "falso-modelo"

    def __init__(self, resposta: dict | None = None):
        self.resposta = resposta or {
            "numero": "9", "data": "2026-01-30", "cnpj": "45678901000175",
            "emitente": "CORRIGIDO PELA IA", "destinatario": "",
            "valor": 900.0, "confianca": 0.95,
            "duvidas": ["CNPJ original estava incompleto"],
        }

    def analisar_documento(self, texto: str, campos: list[str]) -> dict:
        return dict(self.resposta)

    def testar_conexao(self) -> tuple[bool, str]:
        return True, "ok"


@pytest.fixture()
def banco(tmp_path: Path) -> Banco:
    return Banco(tmp_path / "ia.db")


# ---------- autorização ----------

def test_bloqueia_sem_autorizacao(tmp_path: Path, banco: Banco):
    arquivo = tmp_path / "nota.xml"
    arquivo.write_text("<x/>", encoding="utf-8")
    with pytest.raises(analisador.SemAutorizacaoError):
        analisador.analisar_documento(arquivo, "OpenAI",
                                      adaptador=FalsoAdaptador(),
                                      banco=banco)


def test_analisa_com_autorizacao(tmp_path: Path, banco: Banco):
    analisador.definir_autorizacao(banco, True)
    arquivo = tmp_path / "nota.xml"
    arquivo.write_text("<x/>", encoding="utf-8")

    resultado = analisador.analisar_documento(arquivo, "OpenAI",
                                              adaptador=FalsoAdaptador(),
                                              banco=banco)
    assert resultado["cnpj"] == "45678901000175"
    assert resultado["confianca"] == pytest.approx(0.95)


def test_chamada_registrada_na_auditoria(tmp_path: Path, banco: Banco):
    analisador.definir_autorizacao(banco, True)
    arquivo = tmp_path / "nota.xml"
    arquivo.write_text("<x/>", encoding="utf-8")
    analisador.analisar_documento(arquivo, "OpenAI",
                                  adaptador=FalsoAdaptador(), banco=banco)
    auditoria = banco.listar_execucoes(10)
    assert any(e["modulo"] == "ia" and e["acao"] == "analisar_documento"
               for e in auditoria)


# ---------- limite de gastos ----------

def test_gasto_acumula_por_chamada(tmp_path: Path, banco: Banco):
    analisador.definir_autorizacao(banco, True)
    arquivo = tmp_path / "nota.xml"
    arquivo.write_text("<x/>", encoding="utf-8")

    analisador.analisar_documento(arquivo, "OpenAI",
                                  adaptador=FalsoAdaptador(), banco=banco)
    gasto = analisador.gasto_atual_usd(banco)
    assert gasto > 0
    assert gasto <= analisador.limite_mensal_usd(banco)


def test_bloqueia_quando_ultrapassa_limite(tmp_path: Path, banco: Banco):
    analisador.definir_autorizacao(banco, True)
    analisador.definir_limite(banco, 0.0001)  # menos que uma chamada
    arquivo = tmp_path / "nota.xml"
    arquivo.write_text("<x/>", encoding="utf-8")

    with pytest.raises(analisador.LimiteExcedidoError):
        analisador.analisar_documento(arquivo, "OpenAI",
                                      adaptador=FalsoAdaptador(), banco=banco)


def test_resposta_da_ia_e_validada_com_pydantic(tmp_path: Path, banco: Banco):
    analisador.definir_autorizacao(banco, True)
    arquivo = tmp_path / "nota.xml"
    arquivo.write_text("<x/>", encoding="utf-8")
    ruim = FalsoAdaptador({"cnpj": "12345", "confianca": 0.5})  # CNPJ curto

    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        analisador.analisar_documento(arquivo, "OpenAI",
                                      adaptador=ruim, banco=banco)


# ---------- fallback no processamento ----------

def test_fallback_ia_corrige_documento_pendente(tmp_path: Path,
                                                monkeypatch, banco: Banco):
    pasta = tmp_path / "entrada"
    pasta.mkdir()
    gerar(pasta)  # inclui nfe_000009 com CNPJ inválido
    arquivo_ruim = pasta / "nfe_000009_12345.xml"

    analisador.definir_autorizacao(banco, True)
    monkeypatch.setattr("ai.provedores.criar_adaptador",
                        lambda *a, **k: FalsoAdaptador())

    destino = tmp_path / "saida.xlsx"
    df = notas_fiscais.processar_notas(pasta, destino, banco,
                                       provedor_ia="OpenAI")

    corrigida = df[df["Arquivo"] == arquivo_ruim.name]
    assert not corrigida.empty
    assert corrigida.iloc[0]["Status"].startswith("ok (IA")


def test_sem_autorizacao_o_fallback_mantem_pendente(tmp_path: Path,
                                                    monkeypatch,
                                                    banco: Banco):
    pasta = tmp_path / "entrada"
    pasta.mkdir()
    gerar(pasta)
    monkeypatch.setattr("ai.provedores.criar_adaptador",
                        lambda *a, **k: FalsoAdaptador())

    df = notas_fiscais.processar_notas(pasta, tmp_path / "saida.xlsx", banco,
                                       provedor_ia="OpenAI")

    corrigida = df[df["Arquivo"] == "nfe_000009_12345.xml"]
    assert corrigida.iloc[0]["Status"].startswith("pendente")
