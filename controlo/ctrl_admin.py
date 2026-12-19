"""Stub do painel de administração (CU07/CU08), fora do núcleo atual.

Os catálogos são alimentados pelo seed inicial da base de dados.
"""

from __future__ import annotations

from dominio.entidades import ProfissionalSaude, SintomaBase


class ControladorAdmin:
    def gerirSintoma(self, sintoma: SintomaBase) -> None:
        raise NotImplementedError("Gestão de sintomas (CU07) fora do núcleo atual.")

    def gerirProfissional(self, profissional: ProfissionalSaude) -> None:
        raise NotImplementedError("Gestão de profissionais (CU08) fora do núcleo atual.")
