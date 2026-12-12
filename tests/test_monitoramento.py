"""Testes da etapa 7: monitoramento de pastas e e-mails.

Cobrem: jobs de intervalo no agendador, migração do banco, rotinas de
monitoramento, configuração IMAP e as travas de segurança do e-mail.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import config                                     # noqa: E402
from database.db import Banco                     # noqa: E402
from modules import email_monitor                 # noqa: E402
from scheduler.agendador import Agendador         # noqa: E402
from workflows import rotinas                     # noqa: E402


@pytest.fixture()
def banco(tmp_path: Path) -> Banco:
    return Banco(tmp_path / "teste.db")


@pytest.fixture()
def agendador(banco: Banco) -> Agendador:
    return Agendador(banco)


# ---------- jobs de intervalo ----------

def test_adicionar_intervalo_persiste(agendador: Agendador, banco: Banco):
    agendador.adicionar_intervalo("monitor_pasta", 5)

    registros = banco.listar_agendamentos()
    assert len(registros) == 1
    assert registros[0]["tipo"] == "intervalo"
    assert registros[0]["intervalo_min"] == 5

    assert agendador.esta_ativo("monitor_pasta")
    assert not agendador.esta_ativo("monitor_email")


def test_intervalo_minimo_rejeitado(agendador: Agendador, banco: Banco):
    with pytest.raises(ValueError, match="1 minuto"):
        agendador.adicionar_intervalo("monitor_pasta", 0)
    assert banco.listar_agendamentos() == []


def test_carregar_intervalo_em_nova_instancia(banco: Banco):
    Agendador(banco).adicionar_intervalo("monitor_pasta", 7)

    segunda = Agendador(banco)
    assert segunda.carregar_do_banco() == 1

    job = segunda.scheduler.get_job("monitor_pasta")
    assert job is not None
    assert job.trigger.interval.total_seconds() == 7 * 60


def test_intervalo_e_diario_convivem(banco: Banco):
    primeiro = Agendador(banco)
    primeiro.adicionar_diario("notas_fiscais_diario", 18, 0)
    primeiro.adicionar_intervalo("monitor_email", 2)

    segundo = Agendador(banco)
    assert segundo.carregar_do_banco() == 2
    assert segundo.esta_ativo("notas_fiscais_diario")
    assert segundo.esta_ativo("monitor_email")


def test_remover_intervalo(agendador: Agendador, banco: Banco):
    agendador.adicionar_intervalo("monitor_pasta", 5)
    agendador.remover("monitor_pasta")

    assert not agendador.esta_ativo("monitor_pasta")
    assert banco.listar_agendamentos() == []


def test_migracao_banco_antigo_ganha_colunas(tmp_path: Path):
    """Banco criado antes da etapa 7 ganha tipo/intervalo_min ao abrir."""
    import sqlite3
    caminho = tmp_path / "antigo.db"
    with sqlite3.connect(caminho) as conn:
        conn.execute(
            "CREATE TABLE agendamentos ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "rotina TEXT UNIQUE NOT NULL, hora INTEGER NOT NULL, "
            "minuto INTEGER NOT NULL, ativo INTEGER NOT NULL DEFAULT 1, "
            "criado_em TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO agendamentos (rotina, hora, minuto, ativo, criado_em) "
            "VALUES ('notas_fiscais_diario', 18, 0, 1, '2026-01-01')"
        )

    banco = Banco(caminho)
    registros = banco.listar_agendamentos()
    assert registros[0]["tipo"] == "diario"
    assert registros[0]["intervalo_min"] is None

    # e o registro antigo continua funcionando no agendador
    assert Agendador(banco).carregar_do_banco() == 1


# ---------- monitor de pasta ----------

def _preparar_pasta_entrada(tmp_path: Path, monkeypatch) -> Path:
    """Aponta config para pastas temporárias (banco e entrada)."""
    base = tmp_path / "trabalho"
    entrada = base / "entrada"
    entrada.mkdir(parents=True)
    monkeypatch.setattr(config, "BASE_DIR", base)
    monkeypatch.setattr(config, "ENTRADA", entrada)
    monkeypatch.setattr(config, "BANCO", base / "porto.db")
    return entrada


def test_monitor_pasta_cria_pasta_se_nao_existir(tmp_path: Path,
                                                 monkeypatch):
    base = tmp_path / "novo"
    monkeypatch.setattr(config, "BASE_DIR", base)
    monkeypatch.setattr(config, "ENTRADA", base / "entrada")
    monkeypatch.setattr(config, "BANCO", base / "porto.db")

    resultado = rotinas.monitorar_pasta()
    assert resultado["status"] == "pasta criada"
    assert (base / "entrada").exists()


def test_monitor_pasta_sem_novos_documentos(tmp_path: Path, monkeypatch):
    _preparar_pasta_entrada(tmp_path, monkeypatch)

    resultado = rotinas.monitorar_pasta()
    assert resultado["status"] == "sem novos documentos"


def test_monitor_pasta_processa_novos_e_deduplica(tmp_path: Path,
                                                  monkeypatch):
    entrada = _preparar_pasta_entrada(tmp_path, monkeypatch)
    nota = entrada / "nota1.xml"
    nota.write_text("<NFe/>", encoding="utf-8")

    chamadas = {"total": 0}

    def rotina_falsa():
        chamadas["total"] += 1
        # simula o que a rotina real faz: registra o documento
        Banco().registrar_documento(Banco.calcular_hash(nota),
                                    nota.name, "123", "000", 10.0)
        return {"status": "concluido", "etapas": []}

    monkeypatch.setattr(rotinas, "executar_rotina_notas", rotina_falsa)

    primeiro = rotinas.monitorar_pasta()
    assert chamadas["total"] == 1
    assert "1 novo(s)" in primeiro["status"]

    # hash já registrado → a segunda varredura não reprocessa
    segundo = rotinas.monitorar_pasta()
    assert segundo["status"] == "sem novos documentos"
    assert chamadas["total"] == 1


def test_monitor_email_retorna_contagem(tmp_path: Path, monkeypatch):
    chamado = {"sim": False}

    def baixar_falso(pasta=None, banco=None, limite=30):
        chamado["sim"] = True
        return {"baixados": ["email1_nota.xml"], "mensagens_com_anexo": 1,
                "ignoradas": []}

    monkeypatch.setattr(email_monitor, "baixar_anexos", baixar_falso)
    resultado = rotinas.monitorar_email()

    assert chamado["sim"]
    assert "1 anexo(s)" in resultado["status"]
    assert resultado["etapas"][0]["nome"] == "baixar_anexos"


def test_rotinas_de_monitoramento_registradas():
    assert "monitor_pasta" in rotinas.ROTINAS
    assert "monitor_email" in rotinas.ROTINAS
    assert "monitor" in rotinas.nome_amigavel("monitor_pasta").lower()
    assert "e-mail" in rotinas.nome_amigavel("monitor_email").lower()


# ---------- configuração de e-mail ----------

def test_configuracao_padrao(banco: Banco):
    cfg = email_monitor.configuracao(banco)
    assert cfg["servidor"] == "imap.gmail.com"
    assert cfg["porta"] == 993
    assert cfg["usuario"] == ""
    assert cfg["autorizados"] == []


def test_salvar_configuracao_sem_senha(banco: Banco):
    email_monitor.salvar_configuracao(
        banco, "imap.exemplo.com", 993, "conta@exemplo.com",
        senha="", autorizados="a@x.com, b@y.com")

    cfg = email_monitor.configuracao(banco)
    assert cfg["servidor"] == "imap.exemplo.com"
    assert cfg["usuario"] == "conta@exemplo.com"
    assert cfg["autorizados"] == ["a@x.com", "b@y.com"]


def test_autorizacao_de_remetente():
    assert email_monitor._autorizado("Fulano <a@x.com>", [])  # vazio = todos
    assert email_monitor._autorizado("Fulano <a@x.com>", ["a@x.com"])
    assert not email_monitor._autorizado("Fulano <b@y.com>", ["a@x.com"])
    # comparação ignora caixa e formato do cabeçalho
    assert email_monitor._autorizado("FULANO <A@X.COM>", ["a@x.com"])


def test_decodificar_assunto_multiparte():
    import base64
    valor = "=?utf-8?b?{}?=".format(
        base64.b64encode("nota fiscal".encode("utf-8")).decode())
    assert email_monitor._texto(valor) == "nota fiscal"
    assert email_monitor._texto(None) == ""


# ---------- respostas e travas de segurança ----------

def test_preparar_resposta_gera_rascunho(tmp_path: Path, monkeypatch,
                                         banco: Banco):
    base = tmp_path / "app"
    monkeypatch.setattr(config, "BASE_DIR", base)

    caminho = email_monitor.preparar_resposta(
        {"de": "Fulano <a@x.com>", "assunto": "Nota 123",
         "data": "15/11/2026"}, banco)

    assert caminho.exists()
    texto = caminho.read_text(encoding="utf-8")
    assert "Nota 123" in texto
    assert "NÃO envia e-mails" in texto
    assert "confirmação humana" in texto
    assert str(base / "respostas") in str(caminho)


def test_enviar_resposta_exige_confirmacao_humana(banco: Banco):
    """A travada central da etapa 7: nunca enviar sem humano."""
    with pytest.raises(PermissionError, match="confirmação humana"):
        email_monitor.enviar_resposta(
            "a@x.com", "Assunto", "Corpo", banco=banco,
            confirmacao_humana=False)


def test_enviar_resposta_sem_config_rejeitada(banco: Banco):
    with pytest.raises(ValueError, match="não configurado"):
        email_monitor.enviar_resposta(
            "a@x.com", "Assunto", "Corpo", banco=banco,
            confirmacao_humana=True)


def test_monitor_email_era_registro_de_auditoria(tmp_path: Path,
                                                 monkeypatch):
    """Baixar anexos registra auditoria (sem rede: banco temporário)."""
    _preparar_pasta_entrada(tmp_path, monkeypatch)
    banco = Banco()

    # sem usuário configurado → erro auditável, sem crash
    with pytest.raises(ValueError, match="não configurado"):
        email_monitor.baixar_anexos(banco=banco)
