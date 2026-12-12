"""Adaptadores dos provedores de IA (OpenAI, Gemini e Claude).

Todos expõem analisar_documento(texto, campos_solicitados) e devolvem
um dicionário validado por Pydantic antes de chegar às planilhas.
"""

from __future__ import annotations

import config
from ai.base import NotaExtraida, extrair_json

PROMPT = (
    "Você é um extrator de notas fiscais brasileiras. Analise o documento "
    "e devolva APENAS um JSON com os campos: {campos}. Use CNPJ apenas com "
    "dígitos, datas no formato AAAA-MM-DD e valor numérico com ponto. "
    "Inclua 'confianca' de 0 a 1 e 'duvidas' se algo estiver ambíguo."
)


class _Base:
    modelo_padrao: str = ""
    # consumo real da última chamada (tokens), preenchido por chamada:
    # {"modelo": str, "entrada": int, "saida": int} — usado pelo
    # analisador para registrar o gasto efetivo em vez de estimativa.
    ultimo_uso: dict | None = None

    def __init__(self, chave: str, modelo: str | None = None):
        if not chave:
            raise ValueError("Chave de API ausente — configure em Configurações.")
        self.chave = chave
        self.modelo = modelo or self.modelo_padrao
        self.ultimo_uso = None

    def _montar_prompt(self, campos: list[str]) -> str:
        return PROMPT.format(campos=", ".join(campos))

    def _registrar_uso(self, entrada: int | None, saida: int | None) -> None:
        """Guarda o consumo reportado pelo provedor (se disponível)."""
        if entrada is None and saida is None:
            self.ultimo_uso = None
            return
        self.ultimo_uso = {
            "modelo": self.modelo,
            "entrada": int(entrada or 0),
            "saida": int(saida or 0),
        }

    def validar(self, resposta: str) -> dict:
        dados = extrair_json(resposta)
        return NotaExtraida.model_validate(dados).model_dump()

    def testar_conexao(self) -> tuple[bool, str]:
        try:
            self.analisar_documento("NF-e de teste: número 1, valor R$ 10,00",
                                    ["numero", "valor"])
            return True, f"Conexão OK ({self.modelo})"
        except Exception as erro:
            return False, str(erro)


class OpenAIAdapter(_Base):
    modelo_padrao = "gpt-4o-mini"

    def analisar_documento(self, texto: str, campos_solicitados: list[str]) -> dict:
        from openai import OpenAI
        cliente = OpenAI(api_key=self.chave)
        resposta = cliente.chat.completions.create(
            model=self.modelo,
            messages=[{"role": "user",
                       "content": self._montar_prompt(campos_solicitados) + "\n\n" + texto}],
            temperature=0,
        )
        uso = getattr(resposta, "usage", None)
        self._registrar_uso(getattr(uso, "prompt_tokens", None),
                            getattr(uso, "completion_tokens", None))
        return self.validar(resposta.choices[0].message.content or "")


class GeminiAdapter(_Base):
    modelo_padrao = "gemini-2.0-flash"

    def analisar_documento(self, texto: str, campos_solicitados: list[str]) -> dict:
        from google import genai
        cliente = genai.Client(api_key=self.chave)
        resposta = cliente.models.generate_content(
            model=self.modelo,
            contents=self._montar_prompt(campos_solicitados) + "\n\n" + texto,
        )
        meta = getattr(resposta, "usage_metadata", None)
        self._registrar_uso(getattr(meta, "prompt_token_count", None),
                            getattr(meta, "candidates_token_count", None))
        return self.validar(resposta.text or "")


class ClaudeAdapter(_Base):
    modelo_padrao = "claude-sonnet-4-5"

    def analisar_documento(self, texto: str, campos_solicitados: list[str]) -> dict:
        import anthropic
        cliente = anthropic.Anthropic(api_key=self.chave)
        resposta = cliente.messages.create(
            model=self.modelo,
            max_tokens=1024,
            messages=[{"role": "user",
                       "content": self._montar_prompt(campos_solicitados) + "\n\n" + texto}],
        )
        texto_resposta = "".join(b.text for b in resposta.content if hasattr(b, "text"))
        uso = getattr(resposta, "usage", None)
        self._registrar_uso(getattr(uso, "input_tokens", None),
                            getattr(uso, "output_tokens", None))
        return self.validar(texto_resposta)


ADAPTADORES = {
    "OpenAI": OpenAIAdapter,
    "Gemini": GeminiAdapter,
    "Claude": ClaudeAdapter,
}

MODELOS = {
    "OpenAI": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"],
    "Gemini": ["gemini-2.0-flash", "gemini-2.5-flash", "gemini-2.5-pro"],
    "Claude": ["claude-sonnet-4-5", "claude-haiku-4-5", "claude-opus-4-1"],
}


def criar_adaptador(provedor: str, chave: str | None = None,
                    modelo: str | None = None):
    """Fabrica o adaptador do provedor escolhido (chave vem do keyring)."""
    from ai import chaves
    classe = ADAPTADORES[provedor]
    return classe(chave if chave is not None else (chaves.obter_chave(provedor) or ""),
                  modelo)


def _garantir_config() -> None:
    config.garantir_pastas()


_garantir_config()
