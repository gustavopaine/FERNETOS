"""
Preparación de un producto para competir: checklist automático +
manual, sugerencia de micro-ajuste a partir de la cata, y consistencia
entre lotes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, List, Optional, Sequence

from pro import calidad
from pro.calidad import AVISO, FALLA, OK, PENDIENTE, Chequeo
from pro.familias import FamiliaPro
from pro.formulacion import Ingrediente
from pro.modelo_sensorial import Contexto, optimizar, predecir

ITEMS_MANUALES = [
    "Reglamento del concurso leído (categoría, ABV y azúcar admitidos)",
    "Inscripción y pago confirmados",
    "Ficha técnica del producto completa",
    "Etiqueta con nombre, ABV, volumen y número de lote",
    "Cantidad de botellas requerida separada del MISMO lote",
    "Botellas de reserva guardadas (mismo lote)",
    "Embalaje y logística de envío confirmados",
    "Muestra de control guardada para comparar con el feedback del jurado",
]


def checklist_automatico(
    postulacion: Dict,
    lote: Optional[Dict],
    version: Optional[Dict],
    familia: FamiliaPro,
    mediciones: List[Dict],
    otros_lotes_abv: Sequence[float] = (),
    resumen_jurado: Optional[Dict] = None,
    n_respuestas_panel: int = 0,
    hoy: Optional[date] = None,
) -> List[Chequeo]:
    hoy = hoy or date.today()
    out: List[Chequeo] = []
    limite = calidad._fecha(postulacion.get("fecha_limite"))
    if limite:
        dias = (limite - hoy).days
        est = OK if dias >= 14 else (AVISO if dias >= 0 else FALLA)
        out.append(Chequeo("Plazo de inscripción/envío", est, f"{dias} días", "≥ 14 días de margen",
                           "Vencido" if dias < 0 else ""))

    if not lote or not version:
        out.append(Chequeo("Lote asignado", PENDIENTE, detalle="Elegí el lote que vas a enviar."))
        return out

    qc = calidad.evaluar_lote(lote, version, familia, mediciones, hoy)
    estado_qc = calidad.resumen_estado(qc)
    fallas = [c.nombre for c in qc if c.estado == FALLA]
    out.append(Chequeo("Control de calidad del lote", estado_qc, ", ".join(fallas) or "sin fallas",
                       "Todo en verde", "Revisalo en Producción y calidad"))

    if lote.get("estado") not in ("liberado", "embotellado"):
        out.append(Chequeo("Lote liberado", AVISO, lote.get("estado", ""), "embotellado / liberado"))
    else:
        out.append(Chequeo("Lote liberado", OK, lote["estado"]))

    m = calidad.ultimas_mediciones(mediciones)
    decl = postulacion.get("abv_declarado")
    tol = familia.tolerancias.get("abv", 0.3)
    if decl is not None and "abv" in m:
        d = m["abv"] - float(decl)
        out.append(Chequeo("ABV declarado vs. medido", calidad._por_tolerancia(d, tol),
                           f"medido {m['abv']:.2f} %", f"declarado {float(decl):.1f} ± {tol:g}",
                           f"Desvío {d:+.2f}"))
    else:
        out.append(Chequeo("ABV declarado vs. medido", PENDIENTE,
                           detalle="Cargá el ABV a declarar y una medición de ABV del lote."))

    if limite and lote.get("fecha_elaboracion"):
        listo = calidad._fecha(lote["fecha_elaboracion"]) + timedelta(days=familia.maduracion_min_dias)
        out.append(Chequeo("Reposo cumplido a la fecha límite", OK if listo <= limite else FALLA,
                           f"listo el {listo:%d/%m/%Y}", f"antes del {limite:%d/%m/%Y}"))

    if otros_lotes_abv and "abv" in m:
        dmax = max(abs(m["abv"] - x) for x in otros_lotes_abv)
        out.append(Chequeo("Consistencia con otros lotes", calidad._por_tolerancia(dmax, tol),
                           f"máx. Δ ABV {dmax:.2f}", f"≤ {tol:g}"))

    out.append(Chequeo("Validación con panel", OK if n_respuestas_panel >= 6 else (AVISO if n_respuestas_panel else PENDIENTE),
                       f"{n_respuestas_panel} evaluaciones", "≥ 6 evaluaciones del lote/versión"))

    if resumen_jurado and resumen_jurado.get("n"):
        med = resumen_jurado.get("medalla_esperada")
        out.append(Chequeo("Puntaje estimado", OK if med in ("oro", "plata") else (AVISO if med else FALLA),
                           f"{resumen_jurado['media']:.1f}", "nivel medalla",
                           f"Medalla esperada: {med or 'ninguna'}"))
    return out


def progreso(checklist_auto: List[Chequeo], manuales: Dict[str, bool]) -> float:
    total = len(checklist_auto) + len(manuales)
    if not total:
        return 0.0
    hechos = sum(1 for c in checklist_auto if c.estado == OK) + sum(1 for v in manuales.values() if v)
    return hechos / total


@dataclass
class Microajuste:
    dosis_nuevas: Dict[str, float]
    deltas: Dict[str, float]
    perfil_esperado: Dict[str, float]
    ajuste_actual: float
    ajuste_esperado: float
    azucar_nueva: float


def sugerir_microajuste(
    ingredientes: Sequence[Ingrediente],
    dosis_actual: Dict[str, float],
    perfil_medido: Dict[str, float],
    objetivo: Dict[str, float],
    ctx: Contexto,
    pesos: Optional[Dict[str, float]] = None,
    volumen_l: Optional[float] = None,
    agresividad: float = 0.5,
    ajustar_azucar: bool = False,
    rango_azucar=None,
) -> Microajuste:
    """Propone cambios chicos de dosis para cerrar la brecha medida en cata.

    Truco: el modelo nunca predice perfecto, así que se calcula el
    "offset" (medido − predicho) de la versión actual y se busca la
    dosis cuyo predicho + offset quede más cerca del objetivo.
    `agresividad` 0..1: más alto = se permite mover más las dosis.
    """
    from pro.modelo_sensorial import indice_ajuste

    atributos = list(objetivo.keys())
    pred = predecir(ingredientes, dosis_actual, ctx, atributos, recortar=False)
    offset = {a: perfil_medido.get(a, pred[a]) - pred[a] for a in atributos}
    objetivo_modelo = {a: objetivo[a] - offset[a] for a in atributos}
    peso_cambio = max(0.02, (1.0 - agresividad) * 2.0)
    res = optimizar(
        ingredientes, objetivo_modelo, ctx, pesos=pesos, dosis_inicial=dosis_actual,
        volumen_l=volumen_l, peso_cambio=peso_cambio,
        optimizar_azucar=ajustar_azucar, rango_azucar=rango_azucar,
    )
    esperado = {a: min(max(res.perfil[a] + offset[a], 0.0), 10.0) for a in atributos}
    return Microajuste(
        dosis_nuevas=res.dosis_ml_l,
        deltas={k: round(res.dosis_ml_l.get(k, 0.0) - dosis_actual.get(k, 0.0), 2) for k in set(res.dosis_ml_l) | set(dosis_actual)},
        perfil_esperado=esperado,
        ajuste_actual=indice_ajuste(perfil_medido, objetivo, pesos),
        ajuste_esperado=indice_ajuste(esperado, objetivo, pesos),
        azucar_nueva=res.azucar_g_l,
    )
