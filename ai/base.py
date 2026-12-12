"""Contrato comum dos provedores de IA e validação das respostas."""

from __future__ import annotations

import json
from typing import Protocol

from pydantic import BaseModel, Field, field_validator


class NotaExtraida(BaseModel):
    """Estrutura que a IA deve devolver ao analisar um documento."""

    numero: str = ""
    data: str = ""
    cnpj: str = ""
    emitente: str = ""
    destinatario: str = ""
    valor: float = 0.0
    confianca: float = Field(default=0.0, ge=0.0, le=1.0)
    duvidas: list[str] = []

    @field_validator("cnpj")
    @classmethod
    def cnpj_somente_digitos(cls, valor: str) -> str:
        digitos = "".join(ch for ch in valor if ch.isdigit())
        if digitos and len(digitos) != 14:
            raise ValueError("CNPJ deve ter 14 dígitos")
        return digitos


class AdaptadorIA(Protocol):
    """Todos os provedores oferecem a mesma função."""

    def analisar_documento(self, texto: str,
                           campos_solicitados: list[str]) -> dict: ...

    def testar_conexao(self) -> tuple[bool, str]: ...


def extrair_json(resposta: str) -> dict:
    """Aceita JSON puro ou JSON embutido em texto/markdown."""
    texto = resposta.strip()
    if texto.startswith("```"):
        texto = texto.split("```")[1] if texto.count("```") > 1 else texto
        texto = texto.removeprefix("json").strip()
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        inicio, fim = texto.find("{"), texto.rfind("}")
        if inicio != -1 and fim > inicio:
            return json.loads(texto[inicio:fim + 1])
        raise ValueError("A IA não devolveu JSON válido")
