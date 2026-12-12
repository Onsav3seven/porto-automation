"""Editor de fluxos: monta, valida e executa fluxos personalizados.

Um fluxo personalizado é apenas uma lista de ids do catálogo, gravada
no SQLite. Na montagem, cada id é resolvido para o passo correspondente
— código desconhecido é rejeitado tanto na gravação quanto na leitura,
entum nunca se executa algo que não esteja no catálogo.
"""

from __future__ import annotations

from database.db import Banco
from workflows import catalogo
from workflows.motor import Etapa, Fluxo

PREFIXO_ROTINA = "fluxo:"  # prefixo usado para agendar fluxos personalizados


class ErroDeFluxo(ValueError):
    """Fluxo inválido (nome, etapas ou catálogo)."""


def validar_etapas(etapas: list[str]) -> None:
    if not etapas:
        raise ErroDeFluxo("O fluxo precisa de ao menos uma etapa.")
    if len(etapas) > 30:
        raise ErroDeFluxo("Máximo de 30 etapas por fluxo.")
    desconhecidas = [e for e in etapas if e not in catalogo.CATALOGO]
    if desconhecidas:
        raise ErroDeFluxo(
            "Etapa(s) fora do catálogo: " + ", ".join(desconhecidas))


def validar_nome(nome: str) -> str:
    nome = (nome or "").strip()
    if not nome:
        raise ErroDeFluxo("Informe um nome para o fluxo.")
    if len(nome) > 60:
        raise ErroDeFluxo("Nome muito longo (máximo 60 caracteres).")
    return nome


def salvar_fluxo(banco: Banco, nome: str, etapas: list[str]) -> str:
    """Valida e grava o fluxo. Retorna o nome normalizado."""
    nome = validar_nome(nome)
    validar_etapas(etapas)
    banco.salvar_fluxo(nome, list(etapas))
    banco.registrar_execucao("fluxos", "salvar", "ok",
                             f"{nome} ({len(etapas)} etapa(s))")
    return nome


def remover_fluxo(banco: Banco, nome: str) -> None:
    if banco.obter_fluxo(nome) is None:
        raise ErroDeFluxo(f"Fluxo não encontrado: {nome}")
    banco.remover_fluxo(nome)
    banco.registrar_execucao("fluxos", "remover", "ok", nome)


def montar_fluxo(banco: Banco, nome: str) -> Fluxo:
    """Reconstrói o Fluxo (motor) a partir do registro no banco."""
    registro = banco.obter_fluxo(nome)
    if registro is None:
        raise ErroDeFluxo(f"Fluxo não encontrado: {nome}")
    etapas: list[str] = registro["etapas"]
    validar_etapas(etapas)  # leitura também valida (defesa em profundidade)

    passos = [catalogo.CATALOGO[id_] for id_ in etapas]
    return Fluxo(
        nome=nome,
        banco=banco,
        etapas=[Etapa(nome=p.nome, funcao=_com_contexto(p.funcao),
                      critica=p.critica)
                for p in passos],
    )


def _com_contexto(funcao):
    """Envolve o passo aceitando contexto inicial (None) e devolvendo dict."""

    def interno(contexto):
        resultado = funcao(contexto if isinstance(contexto, dict) else {})
        return resultado if isinstance(resultado, dict) else {}

    return interno


def executar_fluxo(banco: Banco, nome: str) -> dict:
    """Monta e executa o fluxo gravado. Resultado segue o motor."""
    fluxo = montar_fluxo(banco, nome)
    resultado = fluxo.executar({})
    banco.registrar_execucao(
        "fluxos", "executar", resultado.get("status", ""),
        f"{nome}: " + ", ".join(f"{e['nome']}={e['status']}"
                                for e in resultado.get("etapas", [])))
    return resultado


def registrar_como_rotina(banco: Banco, nome: str) -> str:
    """Retorna o id de rotina (prefixado) para agendamento do fluxo."""
    registro = banco.obter_fluxo(nome)
    if registro is None:
        raise ErroDeFluxo(f"Fluxo não encontrado: {nome}")
    validar_etapas(registro["etapas"])
    return PREFIXO_ROTINA + nome


def resolver_rotina_customizada(rotina: str, banco: Banco):
    """Resolve 'fluxo:Nome' para a função que executa o fluxo salvo.

    Usado pelo Agendador quando a rotina não está no registro fixo.
    """
    if not rotina.startswith(PREFIXO_ROTINA):
        return None
    nome = rotina[len(PREFIXO_ROTINA):]
    if banco.obter_fluxo(nome) is None:
        raise KeyError(f"Fluxo personalizado desconhecido: {nome}")

    def rodar() -> dict:
        return executar_fluxo(banco, nome)

    return rodar


def listar_para_agendamento(banco: Banco) -> dict[str, str]:
    """Fluxos salvos no formato {rótulo: id_de_rotina} para o combobox."""
    return {
        f"Fluxo: {f['nome']}": PREFIXO_ROTINA + f["nome"]
        for f in banco.listar_fluxos()
    }
