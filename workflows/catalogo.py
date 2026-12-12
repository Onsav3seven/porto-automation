"""Catálogo de etapas disponíveis para o editor de fluxos.

Cada etapa (passo) é um bloco de código conhecido e testado — o banco
de dados guarda apenas os **ids** das etapas, nunca código. Fluxos só
podem ser montados com etapas deste catálogo (validação na gravação e
na leitura).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import config
from modules import arquivos, notas_fiscais, planilhas, relatorios


@dataclass(frozen=True)
class Passo:
    id: str
    nome: str
    descricao: str
    funcao: Callable[[dict], dict]
    critica: bool = True  # falha interrompe o fluxo?


# ---------- implementação dos passos ----------

def _passo_baixar_anexos(ctx: dict) -> dict:
    from modules import email_monitor
    resposta = email_monitor.baixar_anexos()
    ctx = dict(ctx or {})
    ctx["anexos_baixados"] = resposta["baixados"]
    return ctx


def _passo_processar_notas(ctx: dict) -> dict:
    planilha = config.BASE_DIR / "notas_consolidadas.xlsx"
    df = notas_fiscais.processar_notas(config.ENTRADA, planilha)
    ctx = dict(ctx or {})
    ctx["df"] = df
    ctx["planilha"] = planilha
    return ctx


def _passo_gerar_relatorio(ctx: dict) -> dict:
    planilha = ctx.get("planilha") or (
        config.BASE_DIR / "notas_consolidadas.xlsx")
    df = ctx.get("df")
    if df is None:
        if not Path(planilha).exists():
            return ctx  # nada a relatar ainda
    elif getattr(df, "empty", True):
        return ctx
    relatorios.gerar_resumo(planilha)
    return ctx


def _passo_classificar_arquivos(ctx: dict) -> dict:
    arquivos.classificar_pasta(config.ENTRADA, config.ARQUIVOS / "notas")
    return ctx


def _passo_consolidar_planilhas(ctx: dict) -> dict:
    # destino fora da pasta de origem para não reprocessar a si mesmo
    destino = config.BASE_DIR / "consolidado_geral.xlsx"
    planilhas.consolidar(config.RELATORIOS, destino)
    ctx = dict(ctx or {})
    ctx["consolidado"] = destino
    return ctx


# ---------- registro ----------

CATALOGO: dict[str, Passo] = {}


def _registrar(passo: Passo) -> Passo:
    CATALOGO[passo.id] = passo
    return passo


_registrar(Passo(
    id="baixar_anexos_email",
    nome="Baixar anexos de e-mail",
    descricao="Baixa anexos (pdf, xml, xlsx, imagens) das mensagens não "
              "lidas do IMAP para a pasta de entrada. Sem e-mail "
              "configurado, a falha não interrompe o fluxo.",
    funcao=_passo_baixar_anexos,
    critica=False,
))
_registrar(Passo(
    id="processar_notas",
    nome="Processar notas (XML/PDF/imagem)",
    descricao="Lê os documentos da pasta de entrada, deduplica, valida e "
              "gera a planilha consolidada; documentos inconsistentes "
              "ficam pendentes de revisão.",
    funcao=_passo_processar_notas,
))
_registrar(Passo(
    id="gerar_relatorio",
    nome="Gerar relatório com gráfico",
    descricao="Gera o Excel de resumo por emitente (com indicadores e "
              "gráfico) a partir da planilha consolidada. Pula se não "
              "houver notas.",
    funcao=_passo_gerar_relatorio,
))
_registrar(Passo(
    id="classificar_arquivos",
    nome="Classificar arquivos da entrada",
    descricao="Move os documentos da pasta de entrada para "
              "arquivos/notas, separados por tipo (pdf, xml, planilhas, "
              "imagens).",
    funcao=_passo_classificar_arquivos,
    critica=False,
))
_registrar(Passo(
    id="consolidar_planilhas",
    nome="Consolidar planilhas de relatórios",
    descricao="Junta todos os Excel da pasta de relatórios em um único "
              "arquivo (consolidado_geral.xlsx), com a origem de cada "
              "linha.",
    funcao=_passo_consolidar_planilhas,
    critica=False,
))


def nomes_amigaveis() -> list[str]:
    """Rótulos exibidos na interface (id nunca aparece para o usuário)."""
    return [p.nome for p in CATALOGO.values()]


def por_nome_amigavel(nome: str) -> Passo | None:
    for passo in CATALOGO.values():
        if passo.nome == nome:
            return passo
    return None
