"""Testes das correções da auditoria de pré-venda (5 pontos priorizados).

1. CNPJ: dígitos verificadores (Módulo 11) + assinatura digital do XML.
2. Gastos com IA: custo real por tokens em vez de estimativa fixa.
3. Arquivos: colisão de nomes mesmo com várias movimentações no
   mesmo segundo.
4. E-mail: mensagem só marcada como lida após gravar E registrar.
5. Pendentes: reprocessamento explícito (a deduplicação não bloqueia).
"""

from __future__ import annotations

import base64
import hashlib
import sys
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from ai import analisador                          # noqa: E402
from database.db import Banco                      # noqa: E402
from modules import arquivos, assinatura, email_monitor, notas_fiscais  # noqa: E402
from scripts.gerar_notas_exemplo import gerar      # noqa: E402

NS_NFE = "http://www.portalfiscal.inf.br/nfe"
NS_DS = "http://www.w3.org/2000/09/xmldsig#"


@pytest.fixture()
def banco(tmp_path: Path) -> Banco:
    return Banco(tmp_path / "auditoria.db")


# ===========================================================
# 1) CNPJ — dígitos verificadores
# ===========================================================

def test_validar_cnpj_aceita_dvs_corretos():
    for cnpj in ("12345678000195", "98765432000198",
                 "45678901000175", "78901234000105"):
        assert notas_fiscais.validar_cnpj(cnpj), cnpj


def test_validar_cnpj_rejeita_dvs_errados():
    # mesmo tamanho, dígitos verificadores trocados/sorteados
    for cnpj in ("98765432000188", "45678901000123",
                 "78901234000156", "12345678000194"):
        assert not notas_fiscais.validar_cnpj(cnpj), cnpj


def test_validar_cnpj_rejeita_tamanhos_e_repetidos():
    assert not notas_fiscais.validar_cnpj("12345")
    assert not notas_fiscais.validar_cnpj("")
    assert not notas_fiscais.validar_cnpj(None)
    assert not notas_fiscais.validar_cnpj("12.345.678/0001-9")   # 13 dígitos
    assert not notas_fiscais.validar_cnpj("11111111111111")      # repetido


def test_validar_nota_aplica_digito_verificador():
    nota_ok = {"Numero": "1", "CNPJ": "12345678000195",
               "Valor": 10.0, "Data": "2026-01-01"}
    assert notas_fiscais.validar_nota(nota_ok) == []

    nota_ruim = dict(nota_ok, CNPJ="98765432000188")  # 14 dígitos, DV errado
    problemas = notas_fiscais.validar_nota(nota_ruim)
    assert len(problemas) == 1
    assert "verificadores" in problemas[0]


def test_notas_de_exemplo_passam_na_validacao_completa(tmp_path: Path,
                                                       banco: Banco):
    """As 8 notas boas do gerador continuam ok; as 2 ruins, pendentes."""
    pasta = tmp_path / "entrada"
    gerar(pasta)
    df = notas_fiscais.processar_notas(pasta, tmp_path / "saida.xlsx", banco)
    assert (df["Status"] == "ok").sum() == 8
    assert (df["Status"] != "ok").sum() == 2


# ===========================================================
# 1b) Assinatura digital da NF-e
# ===========================================================

def _assinar_xml(caminho: Path) -> None:
    """Assina o XML como a SEFAZ faria (C14N + RSA-SHA1 + cert autoassinado)."""
    from lxml import etree
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.x509.oid import NameOID

    arvore = etree.parse(str(caminho))
    raiz = arvore.getroot()
    inf = raiz.find(f".//{{{NS_NFE}}}infNFe")
    nfe = raiz.find(f".//{{{NS_NFE}}}NFe")
    assert inf is not None and nfe is not None

    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TESTE LTDA")])
    agora = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(nome).issuer_name(nome)
        .public_key(chave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(agora - timedelta(days=1))
        .not_valid_after(agora + timedelta(days=365))
        .sign(chave, hashes.SHA256())
    )

    # digest do corpo da nota (C14N 1.0 do infNFe)
    digest = base64.b64encode(
        hashlib.sha1(etree.tostring(inf, method="c14n")).digest()).decode()

    ass = etree.SubElement(nfe, f"{{{NS_DS}}}Signature")
    signed_info = etree.SubElement(ass, f"{{{NS_DS}}}SignedInfo")
    etree.SubElement(signed_info, f"{{{NS_DS}}}CanonicalizationMethod",
                     Algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315")
    etree.SubElement(signed_info, f"{{{NS_DS}}}SignatureMethod",
                     Algorithm="http://www.w3.org/2000/09/xmldsig#rsa-sha1")
    ref = etree.SubElement(signed_info, f"{{{NS_DS}}}Reference",
                           URI=f"#{inf.get('Id')}")
    etree.SubElement(ref, f"{{{NS_DS}}}DigestMethod",
                     Algorithm="http://www.w3.org/2000/09/xmldsig#sha1")
    etree.SubElement(ref, f"{{{NS_DS}}}DigestValue").text = digest

    assinatura_bytes = chave.sign(
        etree.tostring(signed_info, method="c14n"),
        padding.PKCS1v15(), hashes.SHA1())
    etree.SubElement(ass, f"{{{NS_DS}}}SignatureValue").text = \
        base64.b64encode(assinatura_bytes).decode()

    key_info = etree.SubElement(ass, f"{{{NS_DS}}}KeyInfo")
    dados = etree.SubElement(key_info, f"{{{NS_DS}}}X509Data")
    etree.SubElement(dados, f"{{{NS_DS}}}X509Certificate").text = \
        base64.b64encode(
            cert.public_bytes(serialization.Encoding.DER)).decode()

    arvore.write(str(caminho), xml_declaration=True, encoding="UTF-8")


def test_xml_de_exemplo_sem_assinatura_e_permitido_por_padrao(tmp_path: Path,
                                                              banco: Banco):
    pasta = tmp_path / "entrada"
    gerar(pasta)
    xml = pasta / "nfe_000001_12345678000195.xml"
    assert assinatura.verificar_assinatura(xml) == assinatura.AUSENTE
    assert assinatura.problemas_de_assinatura(xml, banco) == []


def test_exigir_assinatura_bloqueia_xml_sem_assinatura(tmp_path: Path,
                                                       banco: Banco):
    pasta = tmp_path / "entrada"
    gerar(pasta)
    xml = pasta / "nfe_000001_12345678000195.xml"
    assinatura.exigir_assinatura(banco, True)
    problemas = assinatura.problemas_de_assinatura(xml, banco)
    assert problemas and "ausente" in problemas[0]


def test_assinatura_valida_e_verificada(tmp_path: Path):
    pasta = tmp_path / "entrada"
    gerar(pasta)
    xml = pasta / "nfe_000001_12345678000195.xml"
    _assinar_xml(xml)
    assert assinatura.verificar_assinatura(xml) == assinatura.OK
    assert assinatura.problemas_de_assinatura(xml) == []


def test_xml_adulterado_fica_pendente(tmp_path: Path, banco: Banco):
    """Mudar um valor depois da assinatura → pendente, nunca lançado."""
    pasta = tmp_path / "entrada"
    gerar(pasta)
    xml = pasta / "nfe_000001_12345678000195.xml"
    _assinar_xml(xml)
    conteudo = xml.read_text(encoding="utf-8")
    assert "<vNF>7000.00</vNF>" in conteudo
    xml.write_text(conteudo.replace("<vNF>7000.00</vNF>",
                                    "<vNF>7777.00</vNF>"),
                   encoding="utf-8")

    assert assinatura.verificar_assinatura(xml) == assinatura.INVALIDA
    df = notas_fiscais.processar_notas(pasta, tmp_path / "saida.xlsx", banco)
    linha = df[df["Arquivo"] == xml.name]
    assert linha.iloc[0]["Status"].startswith("pendente")
    assert "assinatura" in linha.iloc[0]["Status"]


# ===========================================================
# 2) Gastos com IA — custo real por tokens
# ===========================================================

class AdaptadorComUso:
    """Adaptador de teste que reporta consumo de tokens (como os reais)."""

    def __init__(self, modelo: str = "gpt-4o-mini",
                 entrada: int = 1000, saida: int = 500):
        self.modelo = modelo
        self.ultimo_uso = ({"modelo": modelo, "entrada": entrada,
                            "saida": saida}
                           if modelo or entrada or saida else None)

    def analisar_documento(self, texto: str, campos: list[str]) -> dict:
        return {"numero": "1", "data": "2026-01-01",
                "cnpj": "12345678000195", "emitente": "X",
                "destinatario": "", "valor": 10.0, "confianca": 0.9}


class AdaptadorSemUso:
    """Provedor que não informa consumo (fallback para estimativa)."""

    modelo = "modelo-obscuro"
    ultimo_uso = None

    def analisar_documento(self, texto: str, campos: list[str]) -> dict:
        return {"numero": "1", "data": "2026-01-01",
                "cnpj": "12345678000195", "emitente": "X",
                "destinatario": "", "valor": 10.0, "confianca": 0.9}


def test_custo_real_calculado_por_tokens():
    adaptador = AdaptadorComUso("gpt-4o-mini", entrada=1000, saida=500)
    # 1000 tokens entrada * 0,15 + 500 saída * 0,60 (US$/milhão)
    esperado = (1000 * 0.15 + 500 * 0.60) / 1_000_000
    assert analisador.custo_real_usd(adaptador) == pytest.approx(esperado)


def test_custo_real_sem_uso_ou_modelo_desconhecido_retorna_none():
    assert analisador.custo_real_usd(AdaptadorSemUso()) is None
    assert analisador.custo_real_usd(
        AdaptadorComUso("modelo-inexistente")) is None
    assert analisador.custo_real_usd(object()) is None


def test_gasto_do_mes_usa_custo_real(tmp_path: Path, banco: Banco):
    analisador.definir_autorizacao(banco, True)
    analisador.analisar_texto("nota de teste", "OpenAI",
                              banco=banco, adaptador=AdaptadorComUso())
    esperado = (1000 * 0.15 + 500 * 0.60) / 1_000_000  # 0.00045
    assert analisador.gasto_atual_usd(banco) == pytest.approx(esperado, abs=1e-9)
    # e não a estimativa fixa antiga de 0.0005
    assert analisador.gasto_atual_usd(banco) != pytest.approx(
        analisador.CUSTO_PADRAO_USD, abs=1e-9)


def test_gasto_usa_estimativa_quando_provedor_nao_informa(tmp_path: Path,
                                                          banco: Banco):
    analisador.definir_autorizacao(banco, True)
    analisador.analisar_texto("nota de teste", "OpenAI",
                              banco=banco, adaptador=AdaptadorSemUso())
    assert analisador.gasto_atual_usd(banco) == pytest.approx(
        analisador.CUSTO_PADRAO_USD, abs=1e-9)


def test_auditoria_registra_o_custo_apurado(tmp_path: Path, banco: Banco):
    analisador.definir_autorizacao(banco, True)
    analisador.analisar_texto("nota de teste", "OpenAI",
                              banco=banco, adaptador=AdaptadorComUso())
    linhas = [e for e in banco.listar_execucoes(20)
              if e["modulo"] == "ia" and e["acao"] == "analisar_texto"]
    assert linhas and "custo=US$" in linhas[0]["detalhe"]


# ===========================================================
# 3) Arquivos — colisão de nomes no mesmo segundo
# ===========================================================

def test_classificar_tres_colisoes_no_mesmo_segundo(tmp_path: Path):
    origem = tmp_path / "origem"
    origem.mkdir()
    destino = tmp_path / "destino"

    for conteudo in ("primeiro", "segundo", "terceiro"):
        arquivo = origem / "nota.pdf"
        arquivo.write_text(conteudo, encoding="utf-8")
        alvo = arquivos.classificar_arquivo(arquivo, destino)
        assert alvo.exists()
        assert alvo.read_text(encoding="utf-8") == conteudo

    movidos = list((destino / "pdf").iterdir())
    assert len(movidos) == 3
    assert len({m.name for m in movidos}) == 3, "nomes devem ser únicos"
    assert {m.read_text(encoding="utf-8") for m in movidos} == {
        "primeiro", "segundo", "terceiro"}


def test_classificar_nao_sobrescreve_existente(tmp_path: Path):
    origem = tmp_path / "origem"
    origem.mkdir()
    destino = tmp_path / "destino"
    (destino / "pdf").mkdir(parents=True)
    (destino / "pdf" / "nota.pdf").write_text("antigo", encoding="utf-8")

    origem.joinpath("nota.pdf").write_text("novo", encoding="utf-8")
    alvo = arquivos.classificar_arquivo(origem / "nota.pdf", destino)
    assert (destino / "pdf" / "nota.pdf").read_text(encoding="utf-8") == "antigo"
    assert alvo.read_text(encoding="utf-8") == "novo"


# ===========================================================
# 4) E-mail — marcar como lida só depois de gravar e registrar
# ===========================================================

def _mensagem_com_anexo(uid_nome: str = "nota.xml",
                        remetente: str = "fornecedor@empresa.com.br",
                        conteudo: bytes = b"<NFe>ok</NFe>") -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = remetente
    msg["Subject"] = "Notas do dia"
    msg.set_content("Segue em anexo.")
    msg.add_attachment(conteudo, maintype="application", subtype="xml",
                       filename=uid_nome)
    return msg


class FakeIMAP:
    """IMAP falso: registra quais uids receberam \\Seen."""

    def __init__(self, mensagens: list[tuple[bytes, EmailMessage]]):
        self.mensagens = mensagens
        self.vistos: list[bytes] = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def login(self, usuario, senha):
        return "OK"

    def select(self, caixa):
        return "OK", [b"1"]

    def search(self, *args):
        return "OK", [b" ".join(uid for uid, _ in self.mensagens)]

    def fetch(self, uid, spec):
        for alvo_uid, msg in self.mensagens:
            if alvo_uid == uid:
                return "OK", [(None, msg.as_bytes())]
        return "OK", [None]

    def store(self, uid, comando, flag):
        self.vistos.append(uid)


def _preparar_email(monkeypatch, banco: Banco, mensagens, remetentes=""):
    fake = FakeIMAP(mensagens)
    monkeypatch.setattr(email_monitor.imaplib, "IMAP4_SSL",
                        lambda servidor, porta: fake)
    monkeypatch.setattr(
        email_monitor, "configuracao",
        lambda b=None: {"servidor": "imap.teste.com", "porta": 993,
                        "usuario": "eu@teste.com",
                        "autorizados": [r.strip().lower() for r in
                                        remetentes.split(",") if r.strip()]})
    monkeypatch.setattr(email_monitor, "_senha", lambda u: "x")
    return fake


def test_anexo_gravado_e_registrado_antes_de_marcar_lida(tmp_path: Path,
                                                         monkeypatch,
                                                         banco: Banco):
    msg = _mensagem_com_anexo()
    fake = _preparar_email(monkeypatch, banco, [(b"7", msg)])

    resposta = email_monitor.baixar_anexos(tmp_path / "entrada", banco)

    arquivo = tmp_path / "entrada" / "email7_nota.xml"
    assert arquivo.exists()
    assert arquivo.read_bytes() == b"<NFe>ok</NFe>"
    assert resposta["baixados"] == ["email7_nota.xml"]
    assert resposta["falhas"] == []
    # marcada como lida SÓ depois da gravação conferida
    assert fake.vistos == [b"7"]
    # e registrada na auditoria
    acoes = [e["acao"] for e in banco.listar_execucoes(20)]
    assert "anexo_gravado" in acoes


def test_falha_na_gravacao_deixa_mensagem_nao_lida(tmp_path: Path,
                                                   monkeypatch,
                                                   banco: Banco):
    msg = _mensagem_com_anexo()
    fake = _preparar_email(monkeypatch, banco, [(b"7", msg)])

    original = Path.write_bytes

    def gravacao_truncada(self, dados):
        # simula disco cheio/interrupção: grava só metade
        original(self, dados[: len(dados) // 2])
        return len(dados) // 2

    monkeypatch.setattr(Path, "write_bytes", gravacao_truncada)
    resposta = email_monitor.baixar_anexos(tmp_path / "entrada", banco)

    assert fake.vistos == [], "mensagem com falha NÃO pode ser marcada"
    assert len(resposta["falhas"]) == 1
    assert resposta["baixados"] == []
    # resto parcial removido — não pode cair na pasta de entrada
    assert list((tmp_path / "entrada").glob("email7_*")) == []
    acoes = [e["acao"] for e in banco.listar_execucoes(20)]
    assert "anexo_falha" in acoes
    assert "anexo_gravado" not in acoes


def test_remetente_nao_autorizado_nao_e_baixado_nem_visto(tmp_path: Path,
                                                          monkeypatch,
                                                          banco: Banco):
    msg = _mensagem_com_anexo(remetente="spam@duvidoso.com")
    fake = _preparar_email(monkeypatch, banco, [(b"7", msg)],
                           remetentes="fornecedor@empresa.com.br")

    resposta = email_monitor.baixar_anexos(tmp_path / "entrada", banco)

    assert resposta["baixados"] == []
    assert len(resposta["ignoradas"]) == 1
    assert fake.vistos == []
    assert list((tmp_path / "entrada").glob("email7_*")) == []


# ===========================================================
# 5) Pendentes — reprocessamento explícito
# ===========================================================

def test_liberar_pendentes_so_apaga_pendentes(tmp_path: Path,
                                              banco: Banco):
    banco.registrar_documento("hash1", "ok.xml", "1", "12345678000195", 10.0)
    banco.registrar_documento("hash2", "ruim.xml", "", "", 0.0,
                              status="pendente")
    banco.registrar_documento("hash3", "ruim2.xml", "", "", 0.0,
                              status="pendente: CNPJ inválido")

    assert banco.liberar_pendentes() == 2
    assert banco.ja_processado("hash1")      # lançado continua bloqueado
    assert not banco.ja_processado("hash2")  # pendente liberado
    assert not banco.ja_processado("hash3")


def test_reprocessar_pendentes_reprocessa_sem_perder_planilha(tmp_path: Path,
                                                              banco: Banco):
    pasta = tmp_path / "entrada"
    gerar(pasta)
    destino = tmp_path / "notas.xlsx"

    primeira = notas_fiscais.processar_notas(pasta, destino, banco)
    assert (primeira["Status"] != "ok").sum() == 2

    # sem liberação, nada é reprocessado (deduplicação normal)
    assert notas_fiscais.processar_notas(pasta, destino, banco).empty

    segunda = notas_fiscais.reprocessar_pendentes(pasta, destino, banco)
    assert len(segunda) == 2, "só os pendentes devem voltar"
    assert set(segunda["Arquivo"]) == {"nfe_000009_12345.xml",
                                       "nfe_000010_78901234000105.xml"}

    # a planilha consolidada mantém as 8 notas ok + 2 pendentes = 10
    relido = pd.read_excel(destino)
    assert len(relido) == 10
    assert (relido["Status"] == "ok").sum() == 8

    # auditoria do reprocessamento
    acoes = [e["acao"] for e in banco.listar_execucoes(50)]
    assert "reprocessar_pendentes" in acoes


def test_reprocessar_com_ia_corrige_pendente(tmp_path: Path, banco: Banco,
                                             monkeypatch):
    """Após corrigir a configuração da IA, o reprocess resolve pendentes."""
    pasta = tmp_path / "entrada"
    gerar(pasta)
    destino = tmp_path / "notas.xlsx"
    notas_fiscais.processar_notas(pasta, destino, banco)

    class AdaptadorCorretor:
        modelo = "falso-modelo"
        ultimo_uso = None

        def analisar_documento(self, texto, campos):
            return {"numero": "9", "data": "2026-01-30",
                    "cnpj": "45678901000175",
                    "emitente": "CORRIGIDO PELA IA", "destinatario": "",
                    "valor": 900.0, "confianca": 0.95, "duvidas": []}

    analisador.definir_autorizacao(banco, True)
    monkeypatch.setattr("ai.provedores.criar_adaptador",
                        lambda *a, **k: AdaptadorCorretor())

    df = notas_fiscais.reprocessar_pendentes(pasta, destino, banco,
                                             provedor_ia="OpenAI")
    # o CNPJ inválido (000009) e o valor zerado (000010) foram resolvidos
    # pela IA corrigida
    assert df[df["Arquivo"] == "nfe_000009_12345.xml"].iloc[0][
        "Status"].startswith("ok (IA")

    relido = pd.read_excel(destino)
    assert len(relido) == 10  # nada perdido
    assert (relido["Status"].astype(str).str.startswith("ok")).sum() == 10
