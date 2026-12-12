"""Leitura e processamento de notas fiscais: XML, PDF e imagens (OCR).

Validações de segurança: CNPJ pelos dígitos verificadores, assinatura
digital do XML (verificação local — digest + RSA) e pendência automática
de documentos inconsistentes. Ainda NÃO substitui validador fiscal
completo: falta consulta à cadeia/revogação da SEFAZ e regras de
formatos (NFC-e, CT-e, NF-e rural) e estaduais.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

from database.db import Banco

NS = {"nfe": "http://www.portalfiscal.inf.br/nfe"}

COLUNAS = ["Arquivo", "Numero", "Data", "CNPJ", "Emitente", "Destinatario",
           "Valor", "Status"]

EXTENSOES = (".xml", ".pdf", ".png", ".jpg", ".jpeg")

# ---------- XML (dados estruturados) ----------


def ler_nota(caminho: Path | str) -> dict:
    """Extrai os campos principais de um XML de NF-e."""
    raiz = ET.parse(caminho).getroot()
    inf = raiz.find(".//nfe:infNFe", NS)
    if inf is None:
        raise ValueError("XML não contém uma NF-e válida")

    def campo(nome: str) -> str:
        elemento = inf.find(nome, NS)
        return (elemento.text or "").strip() if elemento is not None else ""

    return {
        "Arquivo": Path(caminho).name,
        "Numero": campo(".//nfe:ide/nfe:nNF"),
        "Data": campo(".//nfe:ide/nfe:dhEmi"),
        "CNPJ": campo(".//nfe:emit/nfe:CNPJ"),
        "Emitente": campo(".//nfe:emit/nfe:xNome"),
        "Destinatario": campo(".//nfe:dest/nfe:xNome"),
        "Valor": campo(".//nfe:total/nfe:ICMSTot/nfe:vNF"),
    }


# ---------- PDF e imagem (texto / OCR) ----------

RE_NUMERO = re.compile(r"(?:Nº|N°|N°\s*NOTA|NOTA\s*Nº?|NÚMERO)\s*[:.]?\s*0*(\d{1,10})",
                       re.IGNORECASE)
RE_CNPJ = re.compile(r"CNPJ\s*[:\s]*([\d./-]{14,20})", re.IGNORECASE)
RE_DATA = re.compile(r"EMISS(?:ÃO|AO)\s*[:\s]*(\d{2}[/-]\d{2}[/-]\d{4})",
                     re.IGNORECASE)
RE_VALOR = re.compile(r"VALOR\s+TOTAL\s+DA\s+NOTA\s*[:\s]*R?\$?\s*([\d.,]+)",
                      re.IGNORECASE)
RE_RAZAO = re.compile(r"(?:RAZÃO\s+SOCIAL|NOME\s+DO\s+EMITENTE)\s*[:\s]*(.+)",
                      re.IGNORECASE)


def _valor_br_para_float(texto: str) -> float:
    texto = texto.strip()
    if "," in texto:                       # formato brasileiro: 7.000,00
        return float(texto.replace(".", "").replace(",", "."))
    return float(texto)


def extrair_dados_do_texto(texto: str, nome_arquivo: str) -> dict:
    """Interpreta o texto de um DANFE (PDF/OCR) com expressões regulares."""
    cnpj = RE_CNPJ.search(texto)
    numero = RE_NUMERO.search(texto)
    data = RE_DATA.search(texto)
    valor = RE_VALOR.search(texto)
    razao = RE_RAZAO.search(texto)

    if not any((cnpj, numero, valor)):
        raise ValueError("Nenhum dado de nota fiscal encontrado no texto")

    return {
        "Arquivo": nome_arquivo,
        "Numero": numero.group(1) if numero else "",
        "Data": data.group(1) if data else "",
        "CNPJ": re.sub(r"\D", "", cnpj.group(1)) if cnpj else "",
        "Emitente": razao.group(1).strip() if razao else "",
        "Destinatario": "",
        "Valor": _valor_br_para_float(valor.group(1)) if valor else "",
    }


def ler_documento(caminho: Path | str) -> dict:
    """Lê XML (estruturado), PDF ou imagem (texto + OCR)."""
    caminho = Path(caminho)
    sufixo = caminho.suffix.lower()
    if sufixo == ".xml":
        return ler_nota(caminho)
    from modules.documentos import extrair_texto
    texto = extrair_texto(caminho)
    if not texto.strip():
        raise ValueError("Documento sem texto legível (OCR indisponível?)")
    return extrair_dados_do_texto(texto, caminho.name)


# ---------- validação e processamento ----------


def validar_cnpj(cnpj: str) -> bool:
    """Valida CNPJ pelo tamanho e pelos dígitos verificadores (Módulo 11).

    Regra da Receita Federal: os 2 últimos dígitos são calculados sobre
    os 12 anteriores — CNPJ com dígitos trocados/sorteados é rejeitado.
    """
    digitos = "".join(ch for ch in str(cnpj or "") if ch.isdigit())
    if len(digitos) != 14 or digitos == digitos[0] * 14:
        return False  # tamanho errado ou todos os dígitos iguais

    base = [int(c) for c in digitos]

    def _dv(parcial: list[int], pesos: list[int]) -> int:
        soma = sum(d * p for d, p in zip(parcial, pesos))
        resto = soma % 11
        return 0 if resto < 2 else 11 - resto

    d1 = _dv(base[:12], [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    d2 = _dv(base[:12] + [d1], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    return base[12] == d1 and base[13] == d2


def validar_nota(nota: dict) -> list[str]:
    """Retorna a lista de problemas que impedem o lançamento automático."""
    problemas: list[str] = []
    if not nota.get("Numero"):
        problemas.append("número da nota ausente")
    if not validar_cnpj(nota.get("CNPJ", "")):
        problemas.append("CNPJ do emitente inválido (dígitos verificadores)")
    try:
        if float(nota.get("Valor") or 0) <= 0:
            problemas.append("valor total zerado")
    except (TypeError, ValueError):
        problemas.append("valor total não numérico")
    if not nota.get("Data"):
        problemas.append("data de emissão ausente")
    return problemas


def _para_nota(resultado: dict, nome_arquivo: str) -> dict:
    """Converte a resposta validada da IA no formato da planilha."""
    return {
        "Arquivo": nome_arquivo,
        "Numero": str(resultado.get("numero", "") or ""),
        "Data": str(resultado.get("data", "") or ""),
        "CNPJ": str(resultado.get("cnpj", "") or ""),
        "Emitente": str(resultado.get("emitente", "") or ""),
        "Destinatario": str(resultado.get("destinatario", "") or ""),
        "Valor": resultado.get("valor", 0.0) or 0.0,
        "_confianca": float(resultado.get("confianca", 0.0)),
        "_duvidas": resultado.get("duvidas", []),
    }


def _analisar_com_ia(caminho: Path, provedor: str, modelo: str | None,
                     banco: Banco) -> dict | None:
    """Fallback: tenta interpretar o documento com IA. Nunca derruba a rotina."""
    try:
        from ai import analisador
        resultado = analisador.analisar_documento(caminho, provedor, modelo,
                                                  banco=banco)
        return _para_nota(resultado, caminho.name)
    except Exception as erro:
        banco.registrar_execucao("notas_fiscais", "ia_fallback", "erro",
                                 f"{caminho.name}: {erro}")
        return None


def processar_notas(pasta: Path | str, destino: Path | str,
                    banco: Banco | None = None,
                    provedor_ia: str | None = None,
                    modelo_ia: str | None = None) -> pd.DataFrame:
    """Lê XMLs, PDFs e imagens da pasta, deduplica e grava a planilha.

    Documentos com erro ou dados inconsistentes ficam pendentes de
    revisão em vez de serem lançados automaticamente. Se `provedor_ia`
    for informado, a IA é usada como fallback para esses documentos
    (somente com autorização e limite configurados na aba IA).
    """
    banco = banco or Banco()
    pasta = Path(pasta)
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)

    arquivos = sorted(f for f in pasta.iterdir()
                      if f.is_file() and f.suffix.lower() in EXTENSOES)

    linhas: list[dict] = []
    pendentes: list[tuple[str, str]] = []

    for arquivo in arquivos:
        hash_doc = Banco.calcular_hash(arquivo)
        if banco.ja_processado(hash_doc):
            banco.registrar_execucao("notas_fiscais", "ignorar_duplicata", "info",
                                     arquivo.name)
            continue

        nota: dict | None
        origem = "documento"
        erro_extracao = ""
        try:
            nota = ler_documento(arquivo)
        except Exception as erro:
            nota, erro_extracao = None, str(erro)

        # Fallback 1: extração falhou (scan ilegível, layout desconhecido)
        if nota is None and provedor_ia:
            nota = _analisar_com_ia(arquivo, provedor_ia, modelo_ia, banco)
            origem = "ia"
        if nota is None:
            pendentes.append((arquivo.name, erro_extracao))
            banco.registrar_documento(hash_doc, arquivo.name, "", "", 0.0,
                                      status="pendente")
            continue

        # Fallback 2: extraído, mas com dados inconsistentes
        problemas = validar_nota(nota)
        if problemas and provedor_ia and origem != "ia":
            alternativa = _analisar_com_ia(arquivo, provedor_ia, modelo_ia, banco)
            if alternativa is not None and not validar_nota(alternativa):
                nota, origem, problemas = alternativa, "ia", []

        # Assinatura digital: checagem do arquivo (a IA não conserta isso,
        # por isso entra depois do fallback — assinatura inválida nunca é
        # lançada automaticamente)
        if arquivo.suffix.lower() == ".xml":
            try:
                from modules import assinatura
                problemas = problemas + assinatura.problemas_de_assinatura(
                    arquivo, banco)
            except Exception as erro:  # verificação indisponível
                banco.registrar_execucao(
                    "notas_fiscais", "verificar_assinatura", "erro",
                    f"{arquivo.name}: {erro}")

        if problemas:
            nota["Status"] = "pendente: " + "; ".join(problemas)
            pendentes.append((arquivo.name, nota["Status"]))
            banco.registrar_documento(hash_doc, arquivo.name, nota["Numero"],
                                      nota["CNPJ"], 0.0, status="pendente")
            linhas.append(nota)
            continue

        confianca = float(nota.pop("_confianca", 0.0))
        nota.pop("_duvidas", None)
        nota["Status"] = (f"ok (IA, confiança {confianca:.2f})"
                          if origem == "ia" else "ok")
        nota["Valor"] = float(nota["Valor"])
        banco.registrar_documento(hash_doc, arquivo.name, nota["Numero"],
                                  nota["CNPJ"], nota["Valor"])
        linhas.append(nota)

    df = pd.DataFrame(linhas, columns=COLUNAS)
    if not df.empty:
        from modules import planilhas
        planilhas.salvar_dataframe(_mesclar_planilha(destino, df), destino)

    banco.registrar_execucao(
        "notas_fiscais", "processar_notas", "ok",
        f"{len(df)} documento(s) lido(s), {len(pendentes)} pendente(s) em {pasta}",
    )
    return df


def _mesclar_planilha(destino: Path, novos: pd.DataFrame) -> pd.DataFrame:
    """Junta o processamento atual com a planilha já existente.

    Sem isso, uma rodada nova (ou o reprocessamento de pendentes)
    sobrescreveria o arquivo e perderia as notas já lançadas. Linhas do
    mesmo arquivo são substituídas pela versão mais recente.
    """
    if not destino.exists():
        return novos
    try:
        anterior = pd.read_excel(destino)
    except Exception:
        return novos
    if "Arquivo" not in anterior.columns:
        return novos
    anterior = anterior[~anterior["Arquivo"].isin(novos["Arquivo"])]
    combinado = pd.concat([anterior, novos], ignore_index=True)
    return combinado.reindex(columns=COLUNAS)


def reprocessar_pendentes(pasta: Path | str, destino: Path | str,
                          banco: Banco | None = None,
                          provedor_ia: str | None = None,
                          modelo_ia: str | None = None) -> pd.DataFrame:
    """Reprocessa explicitamente os documentos pendentes de revisão.

    A deduplicação por hash bloqueia qualquer nova tentativa automática —
    inclusive depois de corrigir a configuração da IA. Esta função libera
    os registros com status "pendente" (documentos já lançados com "ok"
    continuam bloqueados) e roda o processamento normal da pasta.
    """
    banco = banco or Banco()
    liberados = banco.liberar_pendentes()
    df = processar_notas(pasta, destino, banco, provedor_ia, modelo_ia)
    banco.registrar_execucao(
        "notas_fiscais", "reprocessar_pendentes", "ok",
        f"{liberados} pendente(s) liberado(s), "
        f"{len(df)} documento(s) reprocessado(s) em {Path(pasta)}",
    )
    return df
