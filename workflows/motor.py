"""Motor de fluxos automáticos: encadeia tarefas com condições e erros.

Cada etapa recebe o resultado da anterior. Falhas são registradas na
auditoria e interrompem o fluxo, deixando o documento pendente — nunca
lançando dados pela metade.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from database.db import Banco


@dataclass
class Etapa:
    nome: str
    funcao: Callable[[Any], Any]
    condicao: Callable[[Any], bool] | None = None  # pula a etapa se falso
    critica: bool = True  # etapa crítica interrompe o fluxo se falhar


@dataclass
class Fluxo:
    nome: str
    etapas: list[Etapa] = field(default_factory=list)
    banco: Banco = field(default_factory=Banco)

    def executar(self, contexto: Any = None) -> dict:
        resultado: dict[str, Any] = {"fluxo": self.nome, "etapas": []}
        atual = contexto
        for etapa in self.etapas:
            if etapa.condicao is not None and not etapa.condicao(atual):
                resultado["etapas"].append({"nome": etapa.nome, "status": "pulada"})
                continue
            try:
                atual = etapa.funcao(atual)
                resultado["etapas"].append({"nome": etapa.nome, "status": "ok"})
                self.banco.registrar_execucao("workflow", etapa.nome, "ok", "")
            except Exception as erro:
                status = "falhou" if etapa.critica else "ignorada"
                resultado["etapas"].append({"nome": etapa.nome, "status": status,
                                            "erro": str(erro)})
                self.banco.registrar_execucao("workflow", etapa.nome, "erro",
                                              str(erro))
                if etapa.critica:
                    resultado["status"] = "interrompido"
                    return resultado
        resultado["status"] = "concluido"
        return resultado
