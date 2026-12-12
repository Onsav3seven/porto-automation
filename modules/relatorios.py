"""Geração de relatórios (resumo financeiro em Excel com gráfico)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.chart import BarChart, Reference

import config
from database.db import Banco


def gerar_resumo(planilha: Path | str,
                 destino: Path | str | None = None) -> Path:
    """Lê a planilha de notas e gera relatório por emitente.

    Colunas esperadas: Emitente, CNPJ, Numero, Valor, Status.
    """
    df = pd.read_excel(planilha)
    df = df[df["Status"].astype(str).str.startswith("ok")].copy()
    df["Valor"] = pd.to_numeric(df["Valor"], errors="coerce").fillna(0.0)

    resumo = (
        df.groupby(["Emitente", "CNPJ"], as_index=False)
          .agg(Notas=("Numero", "count"), Total=("Valor", "sum"))
          .sort_values("Total", ascending=False)
    )
    resumo["Total"] = resumo["Total"].round(2)

    destino = Path(destino) if destino else (
        config.RELATORIOS / f"relatorio_resumo_{pd.Timestamp.now():%Y%m%d}.xlsx"
    )
    destino.parent.mkdir(parents=True, exist_ok=True)

    with pd.ExcelWriter(destino, engine="openpyxl") as writer:
        resumo.to_excel(writer, sheet_name="Resumo", index=False)
        pd.DataFrame({
            "Indicador": ["Notas lançadas", "Total geral (R$)", "Fornecedor(es)"],
            "Valor": [len(df), round(df["Valor"].sum(), 2), df["CNPJ"].nunique()],
        }).to_excel(writer, sheet_name="Indicadores", index=False)

    _adicionar_grafico(destino)
    Banco().registrar_execucao("relatorios", "gerar_resumo", "ok",
                               f"{destino.name} ({len(df)} notas)")
    return destino


def _adicionar_grafico(caminho: Path) -> None:
    wb = load_workbook(caminho)
    ws = wb["Resumo"]
    if ws.max_row < 2:
        wb.save(caminho)
        return
    grafico = BarChart()
    grafico.title = "Total por emitente"
    grafico.y_axis.title = "R$"
    dados = Reference(ws, min_col=4, min_row=1, max_row=ws.max_row)
    categorias = Reference(ws, min_col=1, min_row=2, max_row=ws.max_row)
    grafico.add_data(dados, titles_from_data=True)
    grafico.set_categories(categorias)
    grafico.height = 9
    grafico.width = 18
    ws.add_chart(grafico, "F2")
    wb.save(caminho)
