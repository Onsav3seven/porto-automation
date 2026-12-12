"""Extração de texto de documentos: PDF (texto ou digitalizado) e imagens.

- PDF com camada de texto: PyMuPDF (rápido e preciso)
- PDF digitalizado / imagem: OCR com Tesseract (se instalado)
"""

from __future__ import annotations

import os
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image

# Caminho padrão do Tesseract no Windows (UB-Mannheim).
TESSERACT_PADRAO = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
IDIOMAS_OCR = "por+eng"

# Pasta do usuário com os idiomas (sem permissão de escrita em Program Files).
_TESSDATA_USUARIO = Path(os.environ.get(
    "LOCALAPPDATA", Path.home())) / "TesseractOCR" / "tessdata"


def _configurar_tesseract() -> None:
    if Path(TESSERACT_PADRAO).exists():
        pytesseract.pytesseract.tesseract_cmd = TESSERACT_PADRAO
    if _TESSDATA_USUARIO.exists() and "TESSDATA_PREFIX" not in os.environ:
        os.environ["TESSDATA_PREFIX"] = str(_TESSDATA_USUARIO)


_configurar_tesseract()


def tesseract_disponivel() -> bool:
    """Informa se o Tesseract está instalado e utilizável."""
    if Path(TESSERACT_PADRAO).exists():
        pytesseract.pytesseract.tesseract_cmd = TESSERACT_PADRAO
        return True
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def _ocr_imagem(imagem: Image.Image) -> str:
    if not tesseract_disponivel():
        return ""
    try:
        return pytesseract.image_to_string(imagem, lang=IDIOMAS_OCR)
    except Exception:
        return pytesseract.image_to_string(imagem)


def extrair_texto_pdf(caminho: Path | str, usar_ocr: bool = True) -> str:
    """Texto do PDF; se não houver camada de texto, tenta OCR."""
    caminho = Path(caminho)
    documento = pymupdf.open(caminho)
    try:
        partes = [pagina.get_text() for pagina in documento]
        texto = "\n".join(partes).strip()
        if texto or not usar_ocr:
            return texto
        # PDF digitalizado: renderiza cada página e passa no OCR
        for pagina in documento:
            pixmap = pagina.get_pixmap(dpi=200)
            imagem = Image.frombytes("RGB", (pixmap.width, pixmap.height),
                                     pixmap.samples)
            texto += "\n" + _ocr_imagem(imagem)
        return texto.strip()
    finally:
        documento.close()


def extrair_texto_imagem(caminho: Path | str) -> str:
    """OCR de imagens (png, jpg, jpeg, tiff, bmp)."""
    caminho = Path(caminho)
    if not tesseract_disponivel():
        raise RuntimeError(
            "Tesseract OCR não encontrado. Instale-o em "
            "C:\\Program Files\\Tesseract-OCR (winget install UB-Mannheim.TesseractOCR)."
        )
    return _ocr_imagem(Image.open(caminho))


def extrair_texto(caminho: Path | str) -> str:
    """Extrai texto de PDF ou imagem conforme a extensão."""
    caminho = Path(caminho)
    sufixo = caminho.suffix.lower()
    if sufixo == ".pdf":
        return extrair_texto_pdf(caminho)
    if sufixo in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
        return extrair_texto_imagem(caminho)
    raise ValueError(f"Formato não suportado para extração de texto: {sufixo}")
