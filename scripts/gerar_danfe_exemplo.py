"""Gera um DANFE em PDF de exemplo (texto puro) para testar a etapa 4.

Uso:
    .venv\\Scripts\\python.exe scripts\\gerar_danfe_exemplo.py [destino]
"""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

DANFE = """DANFE - DOCUMENTO AUXILIAR DA NOTA FISCAL ELETRÔNICA
Nº 0000042  Série 1
EMISSÃO: 15/03/2026
CNPJ: 12.345.678/0001-95
RAZÃO SOCIAL: ALFA DISTRIBUIDORA SA
VALOR TOTAL DA NOTA: R$ 7.000,00
"""


def gerar(destino: Path) -> Path:
    import pymupdf
    destino.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    pagina = doc.new_page()
    pagina.insert_text((72, 100), DANFE, fontsize=12)
    doc.save(destino)
    doc.close()
    return destino


def main() -> None:
    destino = (Path(sys.argv[1]) if len(sys.argv) > 1
               else RAIZ / "sample_data" / "danfe_exemplo.pdf")
    arquivo = gerar(destino)
    print(f"DANFE criado em {arquivo}")


if __name__ == "__main__":
    main()
