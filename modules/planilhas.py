"""Criação, atualização e consolidação de planilhas Excel."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


def salvar_dataframe(df: pd.DataFrame, caminho: Path | str,
                     aba: str = "Notas") -> Path:
    """Grava o DataFrame em Excel com cabeçalho formatado."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    df.to_excel(caminho, sheet_name=aba, index=False)
    formatar_cabecalho(caminho, aba)
    return caminho


def formatar_cabecalho(caminho: Path | str, aba: str) -> None:
    wb = load_workbook(caminho)
    ws = wb[aba]
    preenchimento = PatternFill("solid", fgColor="1F4E78")
    for celula in ws[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = preenchimento
        celula.alignment = Alignment(horizontal="center")
    for coluna in ws.columns:
        maior = max((len(str(c.value)) for c in coluna if c.value is not None),
                    default=8)
        ws.column_dimensions[coluna[0].column_letter].width = min(maior + 2, 45)
    wb.save(caminho)


def atualizar_aba(caminho: Path | str, df: pd.DataFrame, aba: str) -> Path:
    """Substitui (ou cria) uma aba da planilha existente."""
    caminho = Path(caminho)
    if caminho.exists():
        with pd.ExcelWriter(caminho, engine="openpyxl", mode="a",
                            if_sheet_exists="replace") as writer:
            df.to_excel(writer, sheet_name=aba, index=False)
    else:
        df.to_excel(caminho, sheet_name=aba, index=False)
    formatar_cabecalho(caminho, aba)
    return caminho


def consolidar(pasta: Path | str, destino: Path | str) -> Path:
    """Junta todas as planilhas *.xlsx de uma pasta em um único arquivo."""
    pasta = Path(pasta)
    quadros: list[pd.DataFrame] = []
    for arquivo in sorted(pasta.glob("*.xlsx")):
        for aba in pd.ExcelFile(arquivo).sheet_names:
            df = pd.read_excel(arquivo, sheet_name=aba)
            df["Origem"] = arquivo.name
            quadros.append(df)
    consolidado = pd.concat(quadros, ignore_index=True) if quadros else pd.DataFrame()
    return salvar_dataframe(consolidado, destino, aba="Consolidado")
