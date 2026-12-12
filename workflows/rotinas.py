"""Rotina completa de exemplo: notas fiscais -> Excel -> relatório -> arquivo."""

from __future__ import annotations

from pathlib import Path

import config
from database.db import Banco
from modules import arquivos, notas_fiscais, relatorios
from workflows.motor import Etapa, Fluxo


def montar_fluxo_notas() -> Fluxo:
    def processar(_):
        planilha = config.BASE_DIR / "notas_consolidadas.xlsx"
        return notas_fiscais.processar_notas(config.ENTRADA, planilha)

    def gerar_relatorio(df):
        if df is not None and not df.empty:
            relatorios.gerar_resumo(config.BASE_DIR / "notas_consolidadas.xlsx")
        return df

    def arquivar(df):
        if df is None or df.empty:
            return None
        return arquivos.classificar_pasta(config.ENTRADA,
                                          config.ARQUIVOS / "notas")

    return Fluxo(
        nome="notas_fiscais_diario",
        banco=Banco(),
        etapas=[
            Etapa("extrair_notas", processar),
            Etapa("gerar_relatorio", gerar_relatorio),
            Etapa("arquivar_documentos", arquivar, critica=False),
        ],
    )


def executar_rotina_notas() -> dict:
    """Função usada pelo agendamento e pelo botão da interface."""
    return montar_fluxo_notas().executar()


# ---------- rotinas de monitoramento (execução recorrente) ----------


def monitorar_pasta() -> dict:
    """Detecta documentos novos na pasta de entrada e processa.

    Roda em intervalo curto (job de intervalo do Agendador). Arquivos já
    processados são ignorados pela deduplicação — a varredura é barata.
    """
    from modules.notas_fiscais import EXTENSOES

    banco = Banco()
    if not config.ENTRADA.exists():
        config.ENTRADA.mkdir(parents=True, exist_ok=True)
        return {"status": "pasta criada", "etapas": []}

    novos = [f.name for f in sorted(config.ENTRADA.iterdir())
             if f.is_file() and f.suffix.lower() in EXTENSOES
             and not banco.ja_processado(Banco.calcular_hash(f))]

    if not novos:
        return {"status": "sem novos documentos", "etapas": []}

    resultado = executar_rotina_notas()
    resultado["status"] = f"{len(novos)} novo(s): {resultado['status']}"
    return resultado


def monitorar_email() -> dict:
    """Baixa anexos das mensagens não lidas para a pasta de entrada.

    O monitor de pasta (ou a rotina diária) faz o processamento depois.
    E-mail não configurado vira erro auditado — sem derrubar o agendador.
    """
    from modules import email_monitor
    resposta = email_monitor.baixar_anexos()
    return {
        "status": f"{len(resposta['baixados'])} anexo(s) baixado(s)",
        "etapas": [{"nome": "baixar_anexos", "status": "ok"}],
    }


# Registro de rotinas disponíveis para agendamento: id → função.
ROTINAS: dict[str, callable] = {
    "notas_fiscais_diario": executar_rotina_notas,
    "monitor_pasta": monitorar_pasta,
    "monitor_email": monitorar_email,
}


def nome_amigavel(rotina: str) -> str:
    if rotina.startswith("fluxo:"):
        return f"Fluxo: {rotina[6:]}"
    return {
        "notas_fiscais_diario": "Notas fiscais → planilha → relatório (diária)",
        "monitor_pasta": "Monitor de pasta de entrada (a cada minuto)",
        "monitor_email": "Baixar anexos de e-mail (a cada minuto)",
    }.get(rotina, rotina)
