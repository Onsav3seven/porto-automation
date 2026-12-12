"""Testes da etapa 8: editor de fluxos personalizados.

Cobrem: catálogo, validação, persistência, montagem/execução pelo motor,
travas de segurança (só ids do catálogo) e agendamento de fluxos.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from database.db import Banco                     # noqa: E402
from workflows import catalogo, editor            # noqa: E402
from workflows.rotinas import nome_amigavel       # noqa: E402
from scheduler.agendador import Agendador         # noqa: E402


@pytest.fixture()
def banco(tmp_path: Path) -> Banco:
    return Banco(tmp_path / "fluxos.db")


# ---------- catálogo ----------

def test_catalogo_bem_formado():
    assert len(catalogo.CATALOGO) >= 4
    for id_, passo in catalogo.CATALOGO.items():
        assert passo.id == id_
        assert passo.nome and passo.descricao
        assert callable(passo.funcao)
        # NÃO executamos os passos reais aqui (tocariam pastas/e-mail
        # do usuário); a execução real é coberta pelo fluxo de notas.


def test_catalogo_sem_nomes_duplicados():
    nomes = [p.nome for p in catalogo.CATALOGO.values()]
    assert len(nomes) == len(set(nomes))


def test_por_nome_amigavel():
    passo = catalogo.por_nome_amigavel("Processar notas (XML/PDF/imagem)")
    assert passo is not None and passo.id == "processar_notas"
    assert catalogo.por_nome_amigavel("não existe") is None


# ---------- validação ----------

def test_validar_etapas_rejeita_vazio():
    with pytest.raises(editor.ErroDeFluxo, match="uma etapa"):
        editor.validar_etapas([])


def test_validar_etapas_rejeita_id_fora_do_catalogo():
    with pytest.raises(editor.ErroDeFluxo, match="fora do catálogo"):
        editor.validar_etapas(["processar_notas", "rm_rf_total"])


def test_validar_etapas_aceita_ids_conhecidos():
    editor.validar_etapas(["processar_notas", "gerar_relatorio"])


def test_validar_nome():
    with pytest.raises(editor.ErroDeFluxo, match="nome"):
        editor.validar_nome("   ")
    assert editor.validar_nome("  Meu fluxo  ") == "Meu fluxo"


# ---------- persistência ----------

def test_salvar_e_listar_fluxo(banco: Banco):
    nome = editor.salvar_fluxo(banco, "Diário completo",
                               ["processar_notas", "gerar_relatorio"])
    assert nome == "Diário completo"

    fluxos = banco.listar_fluxos()
    assert len(fluxos) == 1
    assert fluxos[0]["etapas"] == ["processar_notas", "gerar_relatorio"]


def test_salvar_substitui_fluxo_existente(banco: Banco):
    editor.salvar_fluxo(banco, "meu", ["processar_notas"])
    editor.salvar_fluxo(banco, "meu", ["gerar_relatorio"])

    assert len(banco.listar_fluxos()) == 1
    assert banco.obter_fluxo("meu")["etapas"] == ["gerar_relatorio"]


def test_salvar_rejeita_etapa_desconhecida(banco: Banco):
    with pytest.raises(editor.ErroDeFluxo, match="fora do catálogo"):
        editor.salvar_fluxo(banco, "hack", ["executar_shell"])
    assert banco.listar_fluxos() == []


def test_remover_fluxo(banco: Banco):
    editor.salvar_fluxo(banco, "temp", ["processar_notas"])
    editor.remover_fluxo(banco, "temp")
    assert banco.listar_fluxos() == []
    with pytest.raises(editor.ErroDeFluxo, match="não encontrado"):
        editor.remover_fluxo(banco, "temp")


# ---------- montagem e execução ----------

def test_montar_fluxo_preserva_ordem(banco: Banco):
    editor.salvar_fluxo(banco, "ordem",
                        ["gerar_relatorio", "processar_notas"])
    fluxo = editor.montar_fluxo(banco, "ordem")
    assert [e.nome for e in fluxo.etapas] == [
        catalogo.CATALOGO["gerar_relatorio"].nome,
        catalogo.CATALOGO["processar_notas"].nome,
    ]


def test_montar_fluxo_inexistente(banco: Banco):
    with pytest.raises(editor.ErroDeFluxo, match="não encontrado"):
        editor.montar_fluxo(banco, "fantasma")


def test_montar_fluxo_com_etapa_removida_do_catalogo(banco: Banco):
    """Defesa em profundidade: id gravado que sumiu do catálogo não roda."""
    banco.salvar_fluxo("antigo", ["processar_notas", "etapa_obsoleta"])
    with pytest.raises(editor.ErroDeFluxo, match="fora do catálogo"):
        editor.montar_fluxo(banco, "antigo")


def test_executar_fluxo_com_passos_falsos(banco: Banco, monkeypatch):
    chamadas: list[str] = []

    def passo_a(ctx: dict) -> dict:
        chamadas.append("a")
        ctx = dict(ctx)
        ctx["valor"] = 1
        return ctx

    def passo_b(ctx: dict) -> dict:
        chamadas.append("b")
        ctx["valor"] += 1
        return ctx

    monkeypatch.setitem(catalogo.CATALOGO, "teste_a",
                        catalogo.Passo("teste_a", "A", "desc", passo_a))
    monkeypatch.setitem(catalogo.CATALOGO, "teste_b",
                        catalogo.Passo("teste_b", "B", "desc", passo_b))

    editor.salvar_fluxo(banco, "falso", ["teste_a", "teste_b"])
    resultado = editor.executar_fluxo(banco, "falso")

    assert resultado["status"] == "concluido"
    assert chamadas == ["a", "b"]  # ordem de execução


def test_executar_fluxo_registra_auditoria(banco: Banco, monkeypatch):
    monkeypatch.setitem(
        catalogo.CATALOGO, "teste_ok",
        catalogo.Passo("teste_ok", "OK", "d", lambda ctx: dict(ctx or {})))
    editor.salvar_fluxo(banco, "auditado", ["teste_ok"])
    editor.executar_fluxo(banco, "auditado")

    acoes = [e["acao"] for e in banco.listar_execucoes(50)]
    assert "salvar" in acoes
    assert "executar" in acoes


def test_falha_critica_interrompe_o_fluxo(banco: Banco, monkeypatch):
    def quebrar(ctx: dict) -> dict:
        raise RuntimeError("quebrou de propósito")

    monkeypatch.setitem(
        catalogo.CATALOGO, "teste_boom",
        catalogo.Passo("teste_boom", "Boom", "d", quebrar))
    monkeypatch.setitem(
        catalogo.CATALOGO, "teste_depois",
        catalogo.Passo("teste_depois", "Depois", "d",
                       lambda ctx: dict(ctx or {})))

    editor.salvar_fluxo(banco, "quebra",
                        ["teste_boom", "teste_depois"])
    resultado = editor.executar_fluxo(banco, "quebra")

    assert resultado["status"] == "interrompido"
    assert len(resultado["etapas"]) == 1


def test_passo_nao_critico_nao_interrompe(banco: Banco, monkeypatch):
    def quebrar(ctx: dict) -> dict:
        raise RuntimeError("sem e-mail configurado")

    monkeypatch.setitem(
        catalogo.CATALOGO, "teste_soft",
        catalogo.Passo("teste_soft", "Soft", "d", quebrar, critica=False))
    monkeypatch.setitem(
        catalogo.CATALOGO, "teste_segue",
        catalogo.Passo("teste_segue", "Segue", "d",
                       lambda ctx: dict(ctx or {})))

    editor.salvar_fluxo(banco, "suave", ["teste_soft", "teste_segue"])
    resultado = editor.executar_fluxo(banco, "suave")

    assert resultado["status"] == "concluido"
    assert [e["status"] for e in resultado["etapas"]] == [
        "ignorada", "ok"]


# ---------- agendamento de fluxos personalizados ----------

def test_registrar_como_rotina(banco: Banco):
    editor.salvar_fluxo(banco, "todo dia", ["processar_notas"])
    rotina = editor.registrar_como_rotina(banco, "todo dia")
    assert rotina == "fluxo:todo dia"
    with pytest.raises(editor.ErroDeFluxo):
        editor.registrar_como_rotina(banco, "inexistente")


def test_agendador_aceita_fluxo_personalizado(banco: Banco, monkeypatch):
    monkeypatch.setitem(
        catalogo.CATALOGO, "teste_agenda",
        catalogo.Passo("teste_agenda", "Ag", "d", lambda ctx: dict(ctx or {})))
    editor.salvar_fluxo(banco, "agendável", ["teste_agenda"])

    agendador = Agendador(banco)
    agendador.adicionar_diario("fluxo:agendável", 9, 30)

    registros = banco.listar_agendamentos()
    assert registros[0]["rotina"] == "fluxo:agendável"
    assert agendador.listar_jobs()[0]["id"] == "fluxo:agendável"


def test_agendador_rejeita_fluxo_inexistente(banco: Banco):
    agendador = Agendador(banco)
    with pytest.raises(KeyError, match="desconhecido"):
        agendador.adicionar_diario("fluxo:apagado", 9, 30)
    assert banco.listar_agendamentos() == []


def test_carregar_do_banco_ignora_fluxo_apagado(banco: Banco, monkeypatch):
    """Fluxo agendado e depois apagado não derruba a carga dos jobs."""
    monkeypatch.setitem(
        catalogo.CATALOGO, "teste_temp",
        catalogo.Passo("teste_temp", "T", "d", lambda ctx: dict(ctx or {})))
    editor.salvar_fluxo(banco, "vai_sumir", ["teste_temp"])
    agendador = Agendador(banco)
    agendador.adicionar_diario("fluxo:vai_sumir", 7, 0)
    editor.remover_fluxo(banco, "vai_sumir")

    total = Agendador(banco).carregar_do_banco()
    assert total == 0  # ignorado, sem exceção


def test_nome_amigavel_de_fluxo():
    assert nome_amigavel("fluxo:Meu fluxo") == "Fluxo: Meu fluxo"


def test_listar_para_agendamento(banco: Banco):
    editor.salvar_fluxo(banco, "Noite", ["processar_notas"])
    mapa = editor.listar_para_agendamento(banco)
    assert mapa == {"Fluxo: Noite": "fluxo:Noite"}
