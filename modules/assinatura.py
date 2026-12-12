"""Verificação da assinatura digital de XMLs de NF-e (padrão IBrasil/xmldsig).

A NF-e distribuída pela SEFAZ é assinada com RSA-SHA1 (ou RSA-SHA256 em
documentos mais novos) sobre o canonicalizado C14N 1.0 do elemento
``infNFe``. Aqui verificamos:

1. o digest (SHA-1/SHA-256) declarado em <Reference> contra o conteúdo
   real do ``infNFe`` — detecta qualquer alteração no corpo da nota;
2. a assinatura do <SignedInfo> com a chave pública do certificado
   embutido em <KeyInfo> — detecta assinatura forjada.

Observações de segurança:
- XML **sem** <Signature> não é bloqueado por padrão (demonstrações e
  XMLs de teste não têm assinatura); ative a exigência com a chave de
  configuração ``nfe_exigir_assinatura`` = "1".
- ``invalida`` sempre vira pendente de revisão — nunca é lançado.
- Verificação só de coerência local: NÃO consulta a cadeia da SEFAZ
  (revogação/O-CSP). Para uso fiscal pleno, validar a cadeia também.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from pathlib import Path

from database.db import Banco

NS_DS = "http://www.w3.org/2000/09/xmldsig#"
NS_NFE = "http://www.portalfiscal.inf.br/nfe"

ALGO_C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
ALGO_SHA1 = "http://www.w3.org/2000/09/xmldsig#sha1"
ALGO_SHA256 = "http://www.w3.org/2000/09/xmldsig#sha256"
ALGO_RSA_SHA1 = "http://www.w3.org/2000/09/xmldsig#rsa-sha1"
ALGO_RSA_SHA256 = "http://www.w3.org/2000/09/xmldsig#rsa-sha256"

CHAVE_EXIGIR = "nfe_exigir_assinatura"

# Status possíveis de verificar_assinatura()
OK = "ok"
AUSENTE = "ausente"
INVALIDA = "invalida"
NAO_VERIFICAVEL = "nao_verificavel"


def assinatura_exigida(banco: Banco | None = None) -> bool:
    """Configuração: XML sem assinatura deve ficar pendente?"""
    banco = banco or Banco()
    return banco.obter_config(CHAVE_EXIGIR, "0") == "1"


def exigir_assinatura(banco: Banco, valor: bool) -> None:
    banco.definir_config(CHAVE_EXIGIR, "1" if valor else "0")


def _c14n(elemento) -> bytes:
    """Canonicalização C14N 1.0 (mesma do xmlsec usado pela SEFAZ)."""
    from lxml import etree
    return etree.tostring(elemento, method="c14n", exclusive=False,
                          with_comments=False)


def _digest(algoritmo: str, conteudo: bytes) -> bytes:
    if algoritmo == ALGO_SHA1:
        return hashlib.sha1(conteudo).digest()
    if algoritmo == ALGO_SHA256:
        return hashlib.sha256(conteudo).digest()
    raise ValueError(f"algoritmo de digest não suportado: {algoritmo}")


def verificar_assinatura(caminho: Path | str) -> str:
    """Verifica a assinatura digital de um XML de NF-e.

    Retorna ``ok``, ``ausente``, ``invalida`` ou ``nao_verificavel``.
    """
    from lxml import etree

    try:
        arvore = etree.parse(str(caminho))
    except Exception:
        return NAO_VERIFICAVEL

    raiz = arvore.getroot()
    assinatura = raiz.find(f".//{{{NS_DS}}}Signature")
    if assinatura is None:
        return AUSENTE

    try:
        # 1) corpo da nota: digest de infNFe bate com <DigestValue>?
        inf = raiz.find(f".//{{{NS_NFE}}}infNFe")
        if inf is None:
            return INVALIDA

        referencia = assinatura.find(
            f"./{{{NS_DS}}}SignedInfo/{{{NS_DS}}}Reference")
        if referencia is None:
            return INVALIDA
        uri = referencia.get("URI", "")
        if uri and uri.lstrip("#") != inf.get("Id", ""):
            return INVALIDA  # assinatura aponta para outra nota

        metodo_digest = referencia.find(f"{{{NS_DS}}}DigestMethod")
        valor_digest = referencia.find(f"{{{NS_DS}}}DigestValue")
        if metodo_digest is None or valor_digest is None:
            return INVALIDA
        esperado = base64.b64decode((valor_digest.text or "").encode())
        if not hmac.compare_digest(
                _digest(metodo_digest.get("Algorithm", ""), _c14n(inf)),
                esperado):
            return INVALIDA  # corpo da nota alterado após a assinatura

        # 2) assinatura do SignedInfo com a chave pública do certificado
        signed_info = assinatura.find(f"{{{NS_DS}}}SignedInfo")
        metodo_sig = assinatura.find(
            f"{{{NS_DS}}}SignedInfo/{{{NS_DS}}}SignatureMethod")
        valor_sig = assinatura.find(f"{{{NS_DS}}}SignatureValue")
        cert_b64 = assinatura.find(
            f"./{{{NS_DS}}}KeyInfo/{{{NS_DS}}}X509Data/"
            f"{{{NS_DS}}}X509Certificate")
        if signed_info is None or metodo_sig is None or \
                valor_sig is None or cert_b64 is None:
            return INVALIDA

        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding

        certificado = x509.load_der_x509_certificate(
            base64.b64decode((cert_b64.text or "").encode()))
        algoritmo_sig = metodo_sig.get("Algorithm", "")
        if algoritmo_sig == ALGO_RSA_SHA1:
            esquema, digest_sig = padding.PKCS1v15(), hashes.SHA1()
        elif algoritmo_sig == ALGO_RSA_SHA256:
            esquema, digest_sig = padding.PKCS1v15(), hashes.SHA256()
        else:
            return INVALIDA
        if assinatura.find(f"{{{NS_DS}}}SignedInfo/"
                           f"{{{NS_DS}}}CanonicalizationMethod") is not None:
            algo_c14n = assinatura.find(
                f"{{{NS_DS}}}SignedInfo/{{{NS_DS}}}CanonicalizationMethod"
            ).get("Algorithm", "")
            if algo_c14n and algo_c14n != ALGO_C14N:
                return INVALIDA

        certificado.public_key().verify(
            base64.b64decode((valor_sig.text or "").encode()),
            _c14n(signed_info), esquema, digest_sig)
        return OK
    except ValueError:
        return NAO_VERIFICAVEL  # digest/estrutura não interpretável
    except Exception:
        return INVALIDA  # assinatura não confere (falha na verificação)


def problemas_de_assinatura(caminho: Path | str,
                            banco: Banco | None = None) -> list[str]:
    """Lista de problemas de assinatura para entrar no fluxo de pendentes."""
    status = verificar_assinatura(caminho)
    if status == INVALIDA:
        return ["assinatura digital da NF-e inválida"]
    if status == AUSENTE and assinatura_exigida(banco):
        return ["assinatura digital ausente (exigida pela configuração)"]
    return []
