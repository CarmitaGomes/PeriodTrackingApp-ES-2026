"""Adaptadores para o exterior: PDF (fpdf2) e sincronização (stub)."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

from dominio.entidades import RegistoDiario, Relatorio
from dominio.interfaces import IGeradorPDF, ISincronizacaoRemota

_TIPOGRAFICOS = str.maketrans(
    {"—": "-", "–": "-", "“": '"', "”": '"', "‘": "'", "’": "'", "…": "...", "€": "EUR"}
)


def _latin1(texto: str) -> str:
    """As fontes base do PDF só suportam Latin-1; o resto (ex.: emojis) vira '?'."""
    return texto.translate(_TIPOGRAFICOS).encode("latin-1", "replace").decode("latin-1")


class _DocumentoRelatorio(FPDF):
    def __init__(self, advertencia: str) -> None:
        super().__init__()
        self._advertencia = _latin1(advertencia)
        self.set_auto_page_break(True, margin=22)

    def footer(self) -> None:
        self.set_y(-18)
        self.set_font("Helvetica", "I", 8)
        self.multi_cell(0, 4, self._advertencia, align="C")

    def titulo(self, texto: str) -> None:
        self.ln(3)
        self.set_font("Helvetica", "B", 13)
        self._linha(texto, 8)

    def paragrafo(self, texto: str) -> None:
        self.set_font("Helvetica", "", 10)
        self._linha(texto, 6)

    def _linha(self, texto: str, altura: int) -> None:
        self.multi_cell(0, altura, _latin1(texto), new_x="LMARGIN", new_y="NEXT")

    def histograma(self, valores: dict[str, int]) -> None:
        self.set_font("Helvetica", "", 10)
        maximo = max(valores.values())
        for designacao, dias in valores.items():
            # a célula pode mudar de página, por isso o y só é lido depois
            self.cell(60, 7, _latin1(designacao))
            largura = 100 * dias / maximo
            self.set_fill_color(176, 58, 98)
            self.rect(self.get_x(), self.get_y() + 1, largura, 5, style="F")
            self.set_x(self.get_x() + largura + 2)
            self.cell(0, 7, str(dias), new_x="LMARGIN", new_y="NEXT")


class AdaptadorRelatorioPDF(IGeradorPDF):
    def exportarPDF(self, relatorio: Relatorio, destino: str) -> str:
        pdf = _DocumentoRelatorio(relatorio.advertenciaClinica)
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(0, 10, _latin1("Relatório do ciclo menstrual"),
                 new_x="LMARGIN", new_y="NEXT")
        pdf.paragrafo(
            f"Período: {relatorio.periodoMeses} meses | "
            f"Emitido em: {relatorio.dataEmissao:%d/%m/%Y}"
        )
        pdf.paragrafo(relatorio.advertenciaClinica)

        for titulo, valores in relatorio.graficosGerados.items():
            pdf.titulo(titulo)
            if valores:
                pdf.histograma(valores)
            else:
                pdf.paragrafo("Sem sintomas registados no período.")

        pdf.titulo("Anomalias fora da norma")
        for dia, designacao, intensidade in relatorio.anomalias:
            pdf.paragrafo(f"{dia:%d/%m/%Y} - {designacao}: {intensidade}")
        if not relatorio.anomalias:
            pdf.paragrafo("Sem anomalias registadas no período.")

        pdf.titulo("Histórico de medicação, notas e lembretes")
        for dia, nota in relatorio.historicoNotas:
            pdf.paragrafo(
                f"{dia:%d/%m/%Y} - Medicação: {nota.medicacao or '-'} | "
                f"Notas: {nota.textoLivre or '-'}"
            )
            for lembrete in nota.lembretes:
                estado = "ativo" if lembrete.ativo else "inativo"
                pdf.paragrafo(
                    f"    Lembrete ({lembrete.tipo}, {estado}): {lembrete.mensagem} "
                    f"- {lembrete.horario:%H:%M}, {lembrete.frequencia}"
                )
        if not relatorio.historicoNotas:
            pdf.paragrafo("Sem notas registadas no período.")

        caminho = Path(destino)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        pdf.output(str(caminho))
        relatorio.caminhoFicheiro = str(caminho)
        return str(caminho)


class ClienteSincronizacaoE2EE(ISincronizacaoRemota):
    """Stub (R3.1): nada sai do dispositivo, logo nunca reporta sucesso."""

    def sincronizar(self, registos: list[RegistoDiario]) -> bool:
        return False
