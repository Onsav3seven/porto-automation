"""Gera 10 notas fiscais XML de exemplo para testar o primeiro marco.

Uso:
    .venv\\Scripts\\python.exe scripts\\gerar_notas_exemplo.py

Por padrão grava em sample_data/notas. Copie-os para a pasta de entrada
(C:\\Users\\<user>\\PortoAutomations\\entrada) e clique em "Processar notas".
"""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

MODELO = """<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe>
    <infNFe versao="4.00" Id="NFe{chave}">
      <ide>
        <cUF>35</cUF><natOp>VENDA DE MERCADORIA</natOp><mod>55</mod>
        <serie>1</serie><nNF>{numero}</nNF>
        <dhEmi>{data}T09:15:00-03:00</dhEmi><tpNF>1</tpNF><indFinal>1</indFinal>
      </ide>
      <emit>
        <CNPJ>{cnpj}</CNPJ><xNome>{emitente}</xNome><IE>110042490114</IE>
        <enderEmit>
          <xLgr>RUA DAS INDUSTRIAS</xLgr><nro>{nro}</nro><xBairro>CENTRO</xBairro>
          <cMun>3550308</cMun><xMun>SAO PAULO</xMun><UF>SP</UF>
          <CEP>01001000</CEP>
        </enderEmit>
      </emit>
      <dest>
        <CNPJ>98765432000198</CNPJ><xNome>EMPRESA DESTINATARIA LTDA</xNome>
        <enderDest>
          <xLgr>AV PRINCIPAL</xLgr><nro>500</nro><xBairro>JARDIM</xBairro>
          <cMun>3550308</cMun><xMun>SAO PAULO</xMun><UF>SP</UF>
          <CEP>02002000</CEP>
        </enderDest>
        <indIEDest>1</indIEDest><IE>123456789</IE>
      </dest>
      <det nItem="1">
        <prod>
          <cProd>SKU-001</cProd><xProd>{produto}</xProd>
          <NCM>84713012</NCM><CFOP>5102</CFOP><uCom>UN</uCom>
          <qCom>{quantidade}.0000</qCom><vUnCom>{unitario:.2f}</vUnCom>
          <vProd>{total:.2f}</vProd>
        </prod>
        <imposto>
          <ICMS>
            <ICMS00><CST>00</CST><modBC>3</modBC><vBC>{total:.2f}</vBC>
            <pICMS>18.00</pICMS><vICMS>{icms:.2f}</vICMS></ICMS00>
          </ICMS>
          <PIS><PISAliq><CST>01</CST><vBC>{total:.2f}</vBC>
            <pPIS>1.65</pPIS><vPIS>{pis:.2f}</vPIS></PISAliq></PIS>
          <COFINS><COFINSAliq><CST>01</CST><vBC>{total:.2f}</vBC>
            <pCOFINS>7.60</pCOFINS><vCOFINS>{cofins:.2f}</vCOFINS>
            </COFINSAliq></COFINS>
        </imposto>
      </det>
      <total>
        <ICMSTot>
          <vBC>{total:.2f}</vBC><vICMS>{icms:.2f}</vICMS>
          <vPIS>{pis:.2f}</vPIS><vCOFINS>{cofins:.2f}</vCOFINS>
          <vNF>{valor:.2f}</vNF>
        </ICMSTot>
      </total>
      <pag><detPag><indPag>0</indPag><tPag>01</tPag>
        <vPag>{valor:.2f}</vPag></detPag></pag>
    </infNFe>
  </NFe>
</nfeProc>
"""

NOTAS = [
    # (numero, data, cnpj, emitente, produto, qtd, unitário)
    # CNPJs com dígitos verificadores válidos (o 000009 tem "12345" de
    # propósito para exercitar a validação → pendente).
    ("000001", "2026-01-10", "12345678000195", "ALFA DISTRIBUIDORA SA",
     "Notebook corporativo", 2, 3500.00),
    ("000002", "2026-01-12", "12345678000195", "ALFA DISTRIBUIDORA SA",
     "Monitor 24 polegadas", 10, 890.00),
    ("000003", "2026-01-15", "98765432000198", "BETA COMERCIO LTDA",
     "Cadeira ergonômica", 5, 620.00),
    ("000004", "2026-01-18", "98765432000198", "BETA COMERCIO LTDA",
     "Mesa de escritório", 3, 1150.00),
    ("000005", "2026-01-20", "45678901000175", "GAMA PAPELARIA EIRELI",
     "Papel A4 (caixa)", 40, 189.90),
    ("000006", "2026-01-22", "45678901000175", "GAMA PAPELARIA EIRELI",
     "Toner laser preto", 8, 310.00),
    ("000007", "2026-01-25", "12345678000195", "ALFA DISTRIBUIDORA SA",
     "Teclado mecânico", 12, 450.00),
    ("000008", "2026-01-28", "78901234000105", "DELTA TECNOSERVICOS LTDA",
     "Manutenção preventiva", 1, 2400.00),
    # 2 com problemas → devem ficar pendentes de revisão
    ("000009", "2026-01-30", "12345", "EMISSOR COM CNPJ INCOMPLETO",
     "Serviço não identificado", 1, 900.00),   # CNPJ inválido
    ("000010", "2026-01-31", "78901234000105", "DELTA TECNOSERVICOS LTDA",
     "Item sem valor", 1, 0.00),                # valor zerado
]


def gerar(destino: Path) -> list[Path]:
    destino.mkdir(parents=True, exist_ok=True)
    criados: list[Path] = []
    for numero, data, cnpj, emitente, produto, qtd, unit in NOTAS:
        total = qtd * unit
        xml = MODELO.format(
            chave=f"3526{numero}00019555001{numero}",
            numero=numero, data=data, cnpj=cnpj, emitente=emitente,
            nro=100 + int(numero), produto=produto, quantidade=qtd,
            unitario=unit, total=total, icms=total * 0.18,
            pis=total * 0.0165, cofins=total * 0.076, valor=total,
        )
        arquivo = destino / f"nfe_{numero}_{cnpj}.xml"
        arquivo.write_text(xml, encoding="utf-8")
        criados.append(arquivo)
    return criados


def main() -> None:
    destino = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "sample_data" / "notas"
    arquivos = gerar(destino)
    print(f"{len(arquivos)} nota(s) criada(s) em {destino}")


if __name__ == "__main__":
    main()
