"""Testes da leitura de PDF e OCR (etapa 4 do plano de desenvolvimento)."""

from __future__ import annotations

import sys
from pathlib import Path

import pymupdf
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from modules import documentos, notas_fiscais            # noqa: E402
from modules.documentos import tesseract_disponivel       # noqa: E402

DANFE = """DANFE - DOCUMENTO AUXILIAR DA NOTA FISCAL ELETRÔNICA
Nº 0000042 Série 1
EMISSÃO: 15/03/2026
CNPJ: 12.345.678/0001-95
RAZÃO SOCIAL: ALFA DISTRIBUIDORA SA
VALOR TOTAL DA NOTA: R$ 7.000,00
"""


def _gerar_pdf_texto(caminho: Path, texto: str) -> Path:
    doc = pymupdf.open()
    pagina = doc.new_page()
    pagina.insert_text((72, 100), texto, fontsize=11)
    doc.save(caminho)
    doc.close()
    return caminho


def _gerar_pdf_imagem(caminho: Path, texto: str) -> Path:
    """PDF só com imagem (simula documento digitalizado)."""
    doc = pymupdf.open()
    pagina = doc.new_page()
    from PIL import Image, ImageDraw
    import io

    img = Image.new("RGB", (700, 300), "white")
    ImageDraw.Draw(img).text((20, 120), texto, fill="black")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    pagina.insert_image(pagina.rect, stream=buffer.getvalue())
    doc.save(caminho)
    doc.close()
    return caminho


def test_extrair_dados_do_texto():
    nota = notas_fiscais.extrair_dados_do_texto(DANFE, "danfe.pdf")
    assert nota["Numero"] == "42"
    assert nota["CNPJ"] == "12345678000195"
    assert nota["Emitente"] == "ALFA DISTRIBUIDORA SA"
    assert nota["Data"] == "15/03/2026"
    assert nota["Valor"] == pytest.approx(7000.00)


def test_extrair_dados_sem_dados_levanta_erro():
    with pytest.raises(ValueError, match="Nenhum dado"):
        notas_fiscais.extrair_dados_do_texto("texto qualquer", "x.pdf")


def test_ler_pdf_com_camada_de_texto(tmp_path: Path):
    pdf = _gerar_pdf_texto(tmp_path / "danfe.pdf", DANFE)
    nota = notas_fiscais.ler_documento(pdf)
    assert nota["Numero"] == "42"
    assert float(nota["Valor"]) == pytest.approx(7000.00)


def test_processar_pdfs_junto_com_xmls(tmp_path: Path):
    pasta = tmp_path / "entrada"
    pasta.mkdir()
    _gerar_pdf_texto(pasta / "danfe.pdf", DANFE)

    from scripts.gerar_notas_exemplo import gerar
    gerar(pasta)

    from database.db import Banco
    df = notas_fiscais.processar_notas(pasta, tmp_path / "saida.xlsx",
                                       Banco(tmp_path / "teste.db"))
    # 10 XMLs + 1 PDF
    assert len(df) == 11
    pdf_lido = df[df["Arquivo"] == "danfe.pdf"]
    assert not pdf_lido.empty
    assert pdf_lido.iloc[0]["Status"] == "ok"


@pytest.mark.skipif(not tesseract_disponivel(),
                    reason="Tesseract OCR não instalado")
def test_ocr_de_imagem_digitalizada(tmp_path: Path):
    """PDF sem camada de texto deve passar pelo OCR."""
    pdf = _gerar_pdf_imagem(tmp_path / "scan.pdf", DANFE)
    texto = documentos.extrair_texto_pdf(pdf)
    assert "12.345.678/0001-95" in texto.replace(" ", "") or "CNPJ" in texto


def test_formato_nao_suportado(tmp_path: Path):
    arquivo = tmp_path / "nota.docx"
    arquivo.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="não suportado"):
        documentos.extrair_texto(arquivo)
