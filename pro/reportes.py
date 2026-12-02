"""
Generación de fichas PDF (versión de receta, lote, dossier de
competencia) con reportlab. Un único constructor genérico de secciones
para que todas las fichas compartan estilo.
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import List, Sequence, Tuple, Union

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_E = getSampleStyleSheet()
_TIT = ParagraphStyle("tit", parent=_E["Title"], textColor=colors.HexColor("#3b1f0e"))
_H2 = ParagraphStyle("h2", parent=_E["Heading2"], textColor=colors.HexColor("#7a2e12"), spaceBefore=10)
_TXT = ParagraphStyle("txt", parent=_E["BodyText"], fontSize=9.5, leading=12)
_CELDA = ParagraphStyle("celda", parent=_E["BodyText"], fontSize=8.5, leading=10)

Seccion = Tuple[str, Union[str, Sequence[Sequence]]]


def _tabla(filas: Sequence[Sequence]) -> Table:
    data = [[Paragraph(str(c), _CELDA) for c in fila] for fila in filas]
    t = Table(data, repeatRows=1, hAlign="LEFT")
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3b1f0e")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9b8a8")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f1ea")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return t


def generar_pdf(titulo: str, subtitulo: str, secciones: List[Seccion]) -> bytes:
    """`secciones`: lista de (encabezado, texto | filas de tabla con header)."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm,
                            topMargin=1.6 * cm, bottomMargin=1.6 * cm, title=titulo)
    el = [Paragraph(titulo, _TIT), Paragraph(subtitulo, _TXT), Spacer(1, 6)]
    for enc, contenido in secciones:
        el.append(Paragraph(enc, _H2))
        if isinstance(contenido, str):
            for p in contenido.split("\n"):
                if p.strip():
                    el.append(Paragraph(p, _TXT))
        elif contenido:
            el.append(_tabla(contenido))
        el.append(Spacer(1, 4))
    el.append(Spacer(1, 10))
    el.append(Paragraph(f"Generado por FernetOS 3 · {datetime.now():%d/%m/%Y %H:%M}", _CELDA))
    doc.build(el)
    return buf.getvalue()
