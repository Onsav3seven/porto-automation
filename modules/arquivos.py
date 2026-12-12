"""Organização de arquivos: classificação em pastas por tipo, empresa e data."""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

EXTENSOES = {
    ".pdf": "pdf",
    ".xml": "xml",
    ".xlsx": "planilhas",
    ".xls": "planilhas",
    ".png": "imagens",
    ".jpg": "imagens",
    ".jpeg": "imagens",
}


def _nome_unico(alvo_dir: Path, stem: str, sufixo: str) -> Path:
    """Nome livre no destino mesmo com várias colisões no mesmo segundo.

    O sufixo de hora sozinho não basta: dois arquivos iguais movidos no
    mesmo segundo gerariam o mesmo nome. Aqui o contador garante que o
    nome não existe antes do move (e o move nunca sobrescreve).
    """
    base = f"{stem}_{datetime.now():%H%M%S}"
    candidato = alvo_dir / f"{base}{sufixo}"
    contador = 1
    while candidato.exists():
        candidato = alvo_dir / f"{base}_{contador}{sufixo}"
        contador += 1
    return candidato


def classificar_arquivo(caminho: Path | str, destino: Path | str,
                        subpasta_por_mes: bool = False) -> Path:
    """Move um arquivo para a subpasta correta dentro do destino."""
    caminho = Path(caminho)
    destino = Path(destino)
    tipo = EXTENSOES.get(caminho.suffix.lower(), "outros")
    alvo_dir = destino / tipo
    if subpasta_por_mes:
        alvo_dir = alvo_dir / datetime.now().strftime("%Y-%m")
    alvo_dir.mkdir(parents=True, exist_ok=True)

    alvo = alvo_dir / caminho.name
    if alvo.exists():
        alvo = _nome_unico(alvo_dir, caminho.stem, caminho.suffix)
    for tentativa in range(100):
        try:
            shutil.move(str(caminho), str(alvo))
            return alvo
        except FileExistsError:
            # outra execução criou o nome entre checar e mover: novo nome
            alvo = _nome_unico(alvo_dir, caminho.stem, caminho.suffix)
    raise OSError(f"Não foi possível mover {caminho.name}: destino ocupado")


def classificar_pasta(pasta: Path | str, destino: Path | str,
                      subpasta_por_mes: bool = False) -> list[Path]:
    pasta = Path(pasta)
    movidos: list[Path] = []
    for arquivo in sorted(pasta.iterdir()):
        if arquivo.is_file() and arquivo.suffix.lower() in EXTENSOES:
            movidos.append(classificar_arquivo(arquivo, destino, subpasta_por_mes))
    return movidos
