"""Gera o PDF do Manual do Usuário a partir de MANUAL.md.

Uso:
    .venv\\Scripts\\python.exe scripts\\gerar_manual_pdf.py [saida.pdf]

Saída padrão: docs/Manual-de-Uso-PortoAutomations-<versão>.pdf
Requer fpdf2 (instalado no venv do projeto).
"""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from fpdf import FPDF                                   # noqa: E402
from fpdf.fonts import FontFace                         # noqa: E402

FONTE = Path(r"C:\Windows\Fonts")
AZUL = (31, 78, 120)
CINZA = (100, 100, 100)


def _sem_backticks(texto: str) -> str:
    """fpdf markdown não entende `código` — remove as crases."""
    return texto.replace("`", "")


def _marcar(texto: str) -> str:
    return _sem_backticks(texto)


class Manual(FPDF):
    def footer(self) -> None:
        if self.page_no() == 1:
            return  # capa sem rodapé
        import config
        self.set_y(-14)
        self.set_font("Arial", "", 8)
        self.set_text_color(*CINZA)
        self.cell(0, 10,
                  f"Porto Automations AI — Manual do Usuário "
                  f"v{config.APP_VERSAO} — página {self.page_no()}",
                  align="C")


def _carregar_fontes(pdf: FPDF) -> None:
    pares = [
        ("Arial", "", "arial.ttf"),
        ("Arial", "B", "arialbd.ttf"),
        ("Arial", "I", "ariali.ttf"),
        ("Arial", "BI", "arialbi.ttf"),
        ("Mono", "", "consola.ttf"),
        ("Mono", "B", "consolab.ttf"),
    ]
    for familia, estilo, arquivo in pares:
        caminho = FONTE / arquivo
        if caminho.exists():
            pdf.add_font(familia, estilo, str(caminho))


def _capa(pdf: FPDF, titulo: str, subtitulo: str) -> None:
    pdf.add_page()
    pdf.set_fill_color(*AZUL)
    pdf.rect(0, 0, pdf.w, 8, style="F")
    pdf.ln(38)
    pdf.set_font("Arial", "B", 30)
    pdf.set_text_color(*AZUL)
    pdf.multi_cell(0, 13, "Porto Automations AI", align="C",
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_font("Arial", "", 16)
    pdf.set_text_color(60, 60, 60)
    pdf.multi_cell(0, 9, "Manual do Usuário", align="C",
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    pdf.set_font("Arial", "", 12)
    pdf.multi_cell(0, 7,
                   "Guia de uso para a empresa cliente\n"
                   "Automação administrativa: notas fiscais, relatórios, "
                   "e-mails,\nagendamento, fluxos e inteligência artificial",
                   align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(24)
    import config
    pdf.set_font("Arial", "B", 12)
    pdf.set_text_color(*AZUL)
    pdf.multi_cell(0, 7, f"Versão {config.APP_VERSAO}", align="C",
                   new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Arial", "", 11)
    pdf.set_text_color(*CINZA)
    pdf.multi_cell(0, 6.5,
                   f"Edição de {date.today().strftime('%d/%m/%Y')}\n"
                   "Desenvolvido por Fernando Vidal Porto",
                   align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_fill_color(*AZUL)
    pdf.rect(0, pdf.h - 8, pdf.w, 8, style="F")


def _titulo_secao(pdf: FPDF, texto: str) -> None:
    if pdf.page_no() > 1:
        pdf.ln(4)
    pdf.set_font("Arial", "B", 14)
    pdf.set_text_color(*AZUL)
    pdf.multi_cell(0, 8, _marcar(texto), markdown=True,
                   new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*AZUL)
    y = pdf.get_y() + 0.5
    pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
    pdf.ln(3)
    pdf.set_text_color(20, 20, 20)


def _subtitulo(pdf: FPDF, texto: str) -> None:
    pdf.ln(2)
    pdf.set_font("Arial", "B", 11.5)
    pdf.set_text_color(*AZUL)
    pdf.multi_cell(0, 6.5, _marcar(texto), markdown=True,
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_text_color(20, 20, 20)


def _paragrafo(pdf: FPDF, texto: str, recuo: float = 0) -> None:
    pdf.set_font("Arial", "", 10)
    pdf.set_text_color(20, 20, 20)
    largura = pdf.epw - recuo
    pdf.set_x(pdf.l_margin + recuo)
    pdf.multi_cell(largura, 5.2, _marcar(texto), markdown=True,
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1.5)


def _item_lista(pdf: FPDF, texto: str, marcador: str) -> None:
    recuo = 5.0
    pdf.set_font("Arial", "", 10)
    pdf.set_text_color(20, 20, 20)
    pdf.set_x(pdf.l_margin + recuo - 3.5)
    pdf.multi_cell(pdf.epw - recuo + 3.5, 5.2,
                   f"{marcador} {_marcar(texto)}", markdown=True,
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(0.6)


def _citacao(pdf: FPDF, texto: str) -> None:
    pdf.set_font("Arial", "I", 9.5)
    pdf.set_text_color(*CINZA)
    pdf.set_x(pdf.l_margin + 5)
    pdf.multi_cell(pdf.epw - 5, 5, _marcar(texto), markdown=True,
                   new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_text_color(20, 20, 20)


def _codigo(pdf: FPDF, linhas: list[str]) -> None:
    pdf.ln(1)
    familia = "Mono" if (FONTE / "consola.ttf").exists() else "Courier"
    pdf.set_font(familia, "", 9)
    pdf.set_text_color(40, 40, 40)
    pdf.set_fill_color(242, 242, 242)
    for linha in linhas:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 4.8, linha or " ", fill=True,
                       new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_text_color(20, 20, 20)


def _tabela(pdf: FPDF, linhas: list[list[str]]) -> None:
    if not linhas:
        return
    pdf.ln(1)
    pdf.set_font("Arial", "", 8.5)
    pdf.set_text_color(20, 20, 20)
    estilo_cabecalho = FontFace(emphasis="BOLD", color=(255, 255, 255),
                                fill_color=AZUL)
    with pdf.table(first_row_as_headings=True,
                   headings_style=estilo_cabecalho,
                   text_align="LEFT", line_height=4.6,
                   padding=(1.2, 1.5, 1.2, 1.5)) as tabela:
        for linha in linhas:
            linha_da_tabela = tabela.row()
            for celula in linha:
                linha_da_tabela.cell(celula)
    pdf.ln(2)


def gerar(entrada: Path, saida: Path) -> Path:
    linhas_md = entrada.read_text(encoding="utf-8").splitlines()

    pdf = Manual(orientation="P", unit="mm", format="A4")
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=18)
    _carregar_fontes(pdf)

    # primeira linha "# ..." vira a capa
    titulo = next((l[2:].strip() for l in linhas_md
                   if l.startswith("# ")), "Manual")
    resto = linhas_md[linhas_md.index("# " + titulo) + 1:]

    _capa(pdf, titulo, "")
    pdf.add_page()  # conteúdo começa na página 2

    i = 0
    while i < len(resto):
        linha = resto[i]
        recuo_continuacao = False

        if not linha.strip() or linha.strip() == "---":
            i += 1
            continue

        if linha.startswith("## "):
            _titulo_secao(pdf, linha[3:].strip())
            i += 1
            continue
        if linha.startswith("### "):
            _subtitulo(pdf, linha[4:].strip())
            i += 1
            continue

        if linha.startswith("```"):
            bloco: list[str] = []
            i += 1
            while i < len(resto) and not resto[i].startswith("```"):
                bloco.append(resto[i])
                i += 1
            i += 1
            _codigo(pdf, bloco)
            continue

        if linha.lstrip().startswith("|"):
            tabela: list[list[str]] = []
            while i < len(resto) and resto[i].lstrip().startswith("|"):
                bruta = resto[i].strip()
                if not re.fullmatch(r"[\s|:\-]+", bruta):  # separador |---|
                    celulas = [c.strip() for c in bruta.strip("|").split("|")]
                    tabela.append(celulas)
                i += 1
            _tabela(pdf, tabela)
            continue

        if linha.startswith("> "):
            bloco_cit: list[str] = [linha[2:].strip()]
            i += 1
            while i < len(resto) and resto[i].startswith("> "):
                bloco_cit.append(resto[i][2:].strip())
                i += 1
            _citacao(pdf, " ".join(bloco_cit))
            continue

        if linha.startswith("- "):
            item = [linha[2:].strip()]
            i += 1
            while i < len(resto) and resto[i].strip() and \
                    not re.match(r"^(\s*)(#|\||>|- |\d+\. |```)", resto[i]):
                item.append(resto[i].strip())
                i += 1
            _item_lista(pdf, " ".join(item), "•")
            continue

        if re.match(r"^\d+\. ", linha):
            item = [linha.strip()]
            i += 1
            while i < len(resto) and resto[i].strip() and \
                    not re.match(r"^(\s*)(#|\||>|- |\d+\. |```)", resto[i]):
                item.append(resto[i].strip())
                i += 1
            _item_lista(pdf, " ".join(item), "")
            continue

        # paragrafo comum (com continuacao de linha)
        paragrafo = [linha.strip()]
        i += 1
        while i < len(resto) and resto[i].strip() and \
                not re.match(r"^(\s*)(#|\||>|- |\d+\. |```|\*\*)", resto[i]):
            paragrafo.append(resto[i].strip())
            i += 1
        _paragrafo(pdf, " ".join(paragrafo))

    saida.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(saida))
    return saida


def main() -> None:
    entrada = RAIZ / "MANUAL.md"
    if len(sys.argv) > 1:
        saida = Path(sys.argv[1])
    else:
        import config
        saida = (RAIZ / "docs" /
                 f"Manual-de-Uso-PortoAutomations-{config.APP_VERSAO}.pdf")
    caminho = gerar(entrada, saida)
    print(f"PDF gerado: {caminho} "
          f"({caminho.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
