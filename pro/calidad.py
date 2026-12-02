"""
Control de calidad de lotes: chequeos contra especificación, desvío de
elaboración (lo que pesaste vs. lo planificado) y cálculo de correcciones
de ABV/azúcar sobre un lote ya hecho.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Dict, List, Optional

import numpy as np
from scipy.optimize import least_squares

from pro import fisica
from pro.familias import FamiliaPro
from pro.fisica import Liquido

OK, AVISO, FALLA, PENDIENTE = "ok", "aviso", "falla", "pendiente"
ICONO = {OK: "🟢", AVISO: "🟡", FALLA: "🔴", PENDIENTE: "⚪"}


@dataclass
class Chequeo:
    nombre: str
    estado: str
    valor: str = ""
    esperado: str = ""
    detalle: str = ""


def _fecha(s) -> Optional[date]:
    if not s:
        return None
    if isinstance(s, date):
        return s if not isinstance(s, datetime) else s.date()
    return datetime.fromisoformat(str(s)[:19]).date()


def ultimas_mediciones(mediciones: List[Dict]) -> Dict[str, float]:
    """Último valor registrado de cada tipo de medición."""
    out = {}
    for m in sorted(mediciones, key=lambda m: m["fecha"]):
        out[m["tipo"]] = float(m["valor"])
    return out


def _por_tolerancia(dif: float, tol: float) -> str:
    if abs(dif) <= tol:
        return OK
    if abs(dif) <= 2 * tol:
        return AVISO
    return FALLA


def evaluar_lote(
    lote: Dict,
    version: Dict,
    familia: FamiliaPro,
    mediciones: List[Dict],
    hoy: Optional[date] = None,
) -> List[Chequeo]:
    hoy = hoy or date.today()
    m = ultimas_mediciones(mediciones)
    obj = version["objetivo"]
    abv_obj = float(obj["abv_pct"])
    az_obj = float(obj["azucar_g_l"])
    tol_abv = familia.tolerancias.get("abv", 0.3)
    tol_az = familia.tolerancias.get("azucar_g_l", 10.0)
    out: List[Chequeo] = []

    # ABV
    abv_med = m.get("abv")
    abv_fuente = "medido"
    if abv_med is None and "densidad" in m:
        abv_med = fisica.abv_desde_densidad(m["densidad"], az_obj)
        abv_fuente = "estimado por densidad (asumiendo azúcar del plan)"
    if abv_med is None:
        out.append(Chequeo("ABV", PENDIENTE, esperado=f"{abv_obj:.1f} ± {tol_abv:g} %",
                           detalle="Registrá ABV (destilación + alcohómetro, o densímetro)."))
    else:
        out.append(Chequeo("ABV", _por_tolerancia(abv_med - abv_obj, tol_abv), f"{abv_med:.2f} % ({abv_fuente})",
                           f"{abv_obj:.1f} ± {tol_abv:g} %", f"Desvío {abv_med - abv_obj:+.2f} puntos"))

    # Azúcar (necesita densidad + ABV real)
    if "densidad" in m and m.get("abv") is not None:
        az_est = fisica.azucar_desde_densidad(m["densidad"], m["abv"])
        out.append(Chequeo("Azúcar", _por_tolerancia(az_est - az_obj, tol_az), f"{az_est:.0f} g/L (por densidad)",
                           f"{az_obj:.0f} ± {tol_az:g} g/L", f"Desvío {az_est - az_obj:+.0f} g/L"))
    else:
        out.append(Chequeo("Azúcar", PENDIENTE, esperado=f"{az_obj:.0f} ± {tol_az:g} g/L",
                           detalle="Necesita densidad y ABV real medidos para estimarse."))

    # Densidad esperada
    if "densidad" in m:
        d_esp = fisica.densidad_producto(abv_obj, az_obj)
        dif = m["densidad"] - d_esp
        out.append(Chequeo("Densidad", _por_tolerancia(dif, 0.002), f"{m['densidad']:.4f} g/ml",
                           f"{d_esp:.4f} g/ml", f"Desvío {dif:+.4f}"))

    if familia.ph:
        if "ph" in m:
            est = OK if familia.ph.contiene(m["ph"]) else AVISO
            out.append(Chequeo("pH", est, f"{m['ph']:.2f}", f"{familia.ph.min:g}–{familia.ph.max:g}"))
        else:
            out.append(Chequeo("pH", PENDIENTE, esperado=f"{familia.ph.min:g}–{familia.ph.max:g}"))

    if familia.turbidez_max_ntu is not None:
        if "turbidez" in m:
            est = OK if m["turbidez"] <= familia.turbidez_max_ntu else FALLA
            out.append(Chequeo("Turbidez", est, f"{m['turbidez']:.1f} NTU", f"≤ {familia.turbidez_max_ntu:g} NTU"))
        else:
            out.append(Chequeo("Turbidez", PENDIENTE, esperado=f"≤ {familia.turbidez_max_ntu:g} NTU"))

    if "prueba_frio" in m:
        out.append(Chequeo("Estabilidad en frío", OK if m["prueba_frio"] >= 1 else FALLA,
                           "Estable" if m["prueba_frio"] >= 1 else "Precipita / enturbia",
                           "Sin precipitado tras 48 h a 0–4 °C"))
    else:
        out.append(Chequeo("Estabilidad en frío", PENDIENTE, esperado="Sin precipitado tras 48 h a 0–4 °C",
                           detalle="Clave en competencia: un turbio en la copa resta en visual."))

    f_elab = _fecha(lote.get("fecha_elaboracion"))
    if f_elab:
        dias = (hoy - f_elab).days
        req = familia.maduracion_min_dias
        est = OK if dias >= req else (AVISO if dias >= req * 0.5 else PENDIENTE)
        out.append(Chequeo("Reposo / maduración", est, f"{dias} días", f"≥ {req} días",
                           "" if dias >= req else f"Faltan {req - dias} días"))

    if "volumen" in m:
        rend = m["volumen"] / float(lote["volumen_l"]) * 100.0
        est = OK if rend >= 97 else (AVISO if rend >= 92 else FALLA)
        out.append(Chequeo("Rendimiento", est, f"{rend:.1f} %", "≥ 97 %",
                           f"{m['volumen']:.2f} L de {float(lote['volumen_l']):.2f} L planificados"))
    return out


def resumen_estado(chequeos: List[Chequeo]) -> str:
    estados = {c.estado for c in chequeos}
    if FALLA in estados:
        return FALLA
    if AVISO in estados:
        return AVISO
    if PENDIENTE in estados:
        return PENDIENTE
    return OK


# ---------------------------------------------------------------------
# Desvío de elaboración
# ---------------------------------------------------------------------
def _liquido_de_linea(linea: Dict, cantidad: float) -> Liquido:
    """`cantidad` en ml (líquidos) o g (azúcar seca)."""
    es_seca = linea["rol"] == "azucar" and abs(linea["masa_g"] - linea["azucar_g"]) < 1e-6
    if es_seca:
        return Liquido(linea["componente"], 0.0, 0.0, 0.0, cantidad)
    az_g_l = linea["azucar_g"] / linea["volumen_ml"] * 1000.0 if linea["volumen_ml"] else 0.0
    return Liquido(linea["componente"], cantidad, linea["abv_pct"], az_g_l)


def cantidad_planificada(linea: Dict) -> float:
    es_seca = linea["rol"] == "azucar" and abs(linea["masa_g"] - linea["azucar_g"]) < 1e-6
    return linea["azucar_g"] if es_seca else linea["volumen_ml"]


def resultado_elaboracion(plan: List[Dict], real: Dict[str, float]) -> fisica.ResultadoMezcla:
    """Predice ABV, azúcar y volumen con las cantidades REALES cargadas."""
    liquidos = []
    for l in plan:
        if l["rol"] == "envase":
            continue
        q = real.get(l["componente"], cantidad_planificada(l))
        liquidos.append(_liquido_de_linea(l, float(q)))
    return fisica.mezclar(liquidos)


# ---------------------------------------------------------------------
# Corrección de un lote ya elaborado
# ---------------------------------------------------------------------
@dataclass
class Correccion:
    alcohol_ml: float
    agua_ml: float
    azucar_g: float
    volumen_final_l: float
    abv_final: float
    azucar_final_g_l: float
    factible: bool
    nota: str


def calcular_correccion(
    volumen_l: float,
    abv_actual: float,
    azucar_actual_g_l: float,
    abv_obj: float,
    azucar_obj_g_l: float,
    alcohol_abv: float = 96.0,
) -> Correccion:
    """Mínimo agregado de alcohol, agua y azúcar para llegar al objetivo.

    Solo se puede AGREGAR (no se saca azúcar ni alcohol): si el objetivo
    exige bajar azúcar, se diluye con agua+alcohol; si exige bajar ABV,
    con agua(+azúcar). Contempla contracción.
    """
    base = Liquido("lote", volumen_l * 1000.0, abv_actual, azucar_actual_g_l)

    def mezcla(x):
        a, w, s = x
        return fisica.mezclar([base, Liquido("alc", a, alcohol_abv), Liquido("agua", w), Liquido("az", 0, 0, 0, s)])

    escala = volumen_l * 1000.0

    def res(x):
        r = mezcla(x)
        return [
            (r.abv_pct - abv_obj) * 10.0,
            (r.azucar_g_l - azucar_obj_g_l) / 5.0,
            1e-3 * (x[0] + x[1] + 0.625 * x[2]) / escala,
        ]

    sol = least_squares(res, x0=[1.0, 1.0, 1.0], bounds=([0, 0, 0], [escala * 3, escala * 3, escala * 3]))
    a, w, s = (float(v) for v in sol.x)
    r = mezcla(sol.x)
    ok = abs(r.abv_pct - abv_obj) < 0.05 and abs(r.azucar_g_l - azucar_obj_g_l) < 1.0
    a, w, s = (0.0 if v < 0.5 else v for v in (a, w, s))
    nota = "" if ok else "No se llega exacto solo agregando; se muestra la mejor aproximación."
    return Correccion(a, w, s, r.volumen_ml / 1000.0, r.abv_pct, r.azucar_g_l, ok, nota)
