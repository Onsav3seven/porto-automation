"""Análise de documentos com inteligência artificial.

Fluxo:
    texto do documento → provedor de IA → JSON → validação Pydantic

Regras de segurança:
- exige autorização explícita da empresa (configuração "ia_autorizado")
- controla limite de gastos por mês antes de cada chamada
- o gasto registrado usa o consumo REAL de tokens informado pelo
  provedor (tabela de preços por modelo); sem uso informado, cai para
  a estimativa configurada — o limite nunca é contado "no escuro"
- chaves ficam no keyring, nunca aqui
- toda chamada é registrada na auditoria (SQLite), com o custo apurado
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from database.db import Banco

# Campos pedidos ao provedor — mesma estrutura do XML de NF-e.
CAMPOS_PADRAO = ["numero", "data", "cnpj", "emitente", "destinatario", "valor"]

# Custo estimado por chamada (US$) — média de prompts curtos em modelos baratos.
# Usado APENAS como fallback quando o provedor não reporta o consumo, e como
# previsão na checagem do limite antes da chamada.
# Pode ser ajustado na configuração "ia_custo_por_chamada_usd".
CUSTO_PADRAO_USD = 0.0005

# Preço conhecido por modelo (US$ por 1 milhão de tokens: entrada, saída).
# Atualize conforme o provedor alterar a tabela — modelos fora daqui caem
# no custo estimado de CHAVE_CUSTO.
PRECO_POR_MILHAO: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-pro": (1.25, 10.00),
    "claude-sonnet-4-5": (3.00, 15.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-opus-4-1": (15.00, 75.00),
}

CHAVE_AUTORIZADO = "ia_autorizado"
CHAVE_LIMITE = "ia_limite_usd"            # limite mensal em dólares
CHAVE_GASTO = "ia_gasto_usd"              # acumulado do mês corrente
CHAVE_MES = "ia_gasto_mes"                # mês do acumulado (AAAA-MM)
CHAVE_CUSTO = "ia_custo_por_chamada_usd"


class LimiteExcedidoError(RuntimeError):
    """Chamada bloqueada porque o limite mensal foi atingido."""


class SemAutorizacaoError(PermissionError):
    """Envio de documentos à IA sem autorização da empresa."""


def _mes_atual() -> str:
    return datetime.now().strftime("%Y-%m")


def autorizado(banco: Banco) -> bool:
    return banco.obter_config(CHAVE_AUTORIZADO, "0") == "1"


def definir_autorizacao(banco: Banco, valor: bool) -> None:
    banco.definir_config(CHAVE_AUTORIZADO, "1" if valor else "0")


def limite_mensal_usd(banco: Banco) -> float:
    return float(banco.obter_config(CHAVE_LIMITE, "10") or 10)


def definir_limite(banco: Banco, valor: float) -> None:
    banco.definir_config(CHAVE_LIMITE, f"{valor:.6f}")


def gasto_atual_usd(banco: Banco) -> float:
    """Gasto acumulado; zera automaticamente quando o mês vira."""
    if banco.obter_config(CHAVE_MES) != _mes_atual():
        return 0.0
    return float(banco.obter_config(CHAVE_GASTO, "0") or 0)


def _custo_por_chamada(banco: Banco) -> float:
    return float(banco.obter_config(CHAVE_CUSTO, str(CUSTO_PADRAO_USD)))


def verificar_limite(banco: Banco) -> None:
    """Bloqueia a chamada se o limite mensal já foi atingido."""
    limite = limite_mensal_usd(banco)
    gasto = gasto_atual_usd(banco) + _custo_por_chamada(banco)
    if limite > 0 and gasto > limite:
        raise LimiteExcedidoError(
            f"Limite mensal de IA atingido (US$ {gasto:.4f} de "
            f"US$ {limite:.2f}). Aumente o limite nas configurações."
        )


def custo_real_usd(adaptador) -> float | None:
    """Custo da última chamada a partir do consumo reportado pelo provedor.

    Retorna ``None`` quando o provedor não informou tokens ou o modelo
    não tem preço conhecido — nesses casos o chamador usa a estimativa.
    """
    uso = getattr(adaptador, "ultimo_uso", None)
    if not uso:
        return None
    preco = PRECO_POR_MILHAO.get(str(uso.get("modelo", "")))
    if preco is None:
        return None
    preco_entrada, preco_saida = preco
    tokens_in = int(uso.get("entrada", 0) or 0)
    tokens_out = int(uso.get("saida", 0) or 0)
    if tokens_in == 0 and tokens_out == 0:
        return None
    return (tokens_in * preco_entrada + tokens_out * preco_saida) / 1_000_000


def _registrar_gasto(banco: Banco, custo: float | None = None) -> float:
    """Acumula o gasto do mês. Usa o custo real informado, senão a estimativa."""
    custo = custo if custo is not None else _custo_por_chamada(banco)
    gasto = gasto_atual_usd(banco) + custo
    banco.definir_config(CHAVE_GASTO, f"{gasto:.6f}")
    banco.definir_config(CHAVE_MES, _mes_atual())
    return custo


def _extrair_texto(caminho: Path) -> str:
    sufixo = caminho.suffix.lower()
    if sufixo == ".xml":
        return caminho.read_text(encoding="utf-8", errors="ignore")
    from modules.documentos import extrair_texto
    return extrair_texto(caminho)


def analisar_documento(caminho: Path | str, provedor: str,
                       modelo: str | None = None,
                       banco: Banco | None = None,
                       campos: list[str] | None = None,
                       adaptador=None) -> dict:
    """Envia o documento à IA e devolve os campos validados por Pydantic."""
    banco = banco or Banco()
    caminho = Path(caminho)

    if not autorizado(banco):
        raise SemAutorizacaoError(
            "Envio de documentos à IA não autorizado — ative a autorização "
            "na aba IA."
        )
    verificar_limite(banco)

    if adaptador is None:
        from ai.provedores import criar_adaptador
        adaptador = criar_adaptador(provedor, modelo=modelo)

    texto = _extrair_texto(caminho)
    if not texto.strip():
        raise ValueError("Documento sem texto — OCR indisponível?")

    from ai.base import NotaExtraida
    resultado = NotaExtraida.model_validate(
        adaptador.analisar_documento(texto, campos or CAMPOS_PADRAO)
    ).model_dump()

    custo = _registrar_gasto(banco, custo_real_usd(adaptador))
    banco.registrar_execucao(
        "ia", "analisar_documento", "ok",
        f"{caminho.name} via {provedor}/{getattr(adaptador, 'modelo', modelo)} "
        f"confiança={resultado.get('confianca', 0):.2f} custo=US$ {custo:.6f}",
    )
    return resultado


def analisar_texto(texto: str, provedor: str, modelo: str | None = None,
                   banco: Banco | None = None,
                   campos: list[str] | None = None,
                   adaptador=None) -> dict:
    """Mesma análise, partindo de texto já extraído."""
    banco = banco or Banco()
    if not autorizado(banco):
        raise SemAutorizacaoError(
            "Envio de conteúdo à IA não autorizado — ative a autorização "
            "na aba IA."
        )
    verificar_limite(banco)

    if adaptador is None:
        from ai.provedores import criar_adaptador
        adaptador = criar_adaptador(provedor, modelo=modelo)

    from ai.base import NotaExtraida
    resultado = NotaExtraida.model_validate(
        adaptador.analisar_documento(texto, campos or CAMPOS_PADRAO)
    ).model_dump()
    custo = _registrar_gasto(banco, custo_real_usd(adaptador))
    banco.registrar_execucao("ia", "analisar_texto", "ok",
                             f"{provedor} confiança="
                             f"{resultado.get('confianca', 0):.2f} "
                             f"custo=US$ {custo:.6f}")
    return resultado


def situacao_ia(banco: Banco | None = None) -> dict:
    """Resumo para a interface: autorização, limite e gasto do mês."""
    banco = banco or Banco()
    return {
        "autorizado": autorizado(banco),
        "limite_usd": limite_mensal_usd(banco),
        "gasto_usd": gasto_atual_usd(banco),
        "mes": _mes_atual(),
    }
