"""
Física de mezclas hidroalcohólicas azucaradas (a 20 °C).

Por qué importa: el alcohol y el agua NO suman volúmenes. 52 ml de etanol
+ 48 ml de agua dan ~96,4 ml, no 100. En un fernet a 40 % eso es un
error de ~2-3 % de volumen (y por lo tanto de ABV y de g/L de azúcar) si
se calcula "por regla de tres". Este módulo trabaja en masas y vuelve a
volumen con la densidad real de la mezcla.

Fuentes de los datos:
- Densidad etanol-agua a 20 °C vs. % en masa: tabla estándar (CRC
  Handbook, "Concentrative properties of aqueous solutions"),
  interpolada con PCHIP (monótona, sin oscilaciones).
- Sacarosa disuelta: volumen específico aparente ~0,625 ml/g.
- Brix ↔ densidad relativa para jarabes de sacarosa pura: fórmula
  empírica de uso habitual en industria (error < 0,1 °Bx hasta 70 °Bx).

Supuestos explícitos: se ignora el extracto seco no azucarado de
tinturas y vinos (en general < 2-3 % del total, ver `extracto_g_l` en el
solver si querés cargarlo), y todas las mediciones se asumen a 20 °C.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable, Optional, Tuple

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq

DENSIDAD_ETANOL = 0.78924  # g/ml a 20 °C
DENSIDAD_AGUA = 0.99820  # g/ml a 20 °C
VOLUMEN_ESPECIFICO_SACAROSA = 0.625  # ml/g en solución

# % masa de etanol -> densidad g/ml a 20 °C
_TABLA_MASA = np.array(
    [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100],
    dtype=float,
)
_TABLA_DENS = np.array(
    [
        0.99820, 0.98938, 0.98187, 0.97514, 0.96864, 0.96168, 0.95382,
        0.94494, 0.93518, 0.92472, 0.91384, 0.90258, 0.89113, 0.87948,
        0.86766, 0.85564, 0.84344, 0.83095, 0.81797, 0.80424, 0.78934,
    ]
)


@lru_cache(maxsize=1)
def _mapas():
    interp_w = PchipInterpolator(_TABLA_MASA / 100.0, _TABLA_DENS)
    w = np.linspace(0.0, 1.0, 4001)
    rho = interp_w(w)
    abv = w * rho / DENSIDAD_ETANOL * 100.0
    abv[-1] = 100.0
    return interp_w, w, rho, abv


def densidad_por_fraccion_masica(w: float) -> float:
    interp_w, *_ = _mapas()
    return float(interp_w(min(max(w, 0.0), 1.0)))


def densidad_hidroalcoholica(abv_pct: float) -> float:
    """Densidad (g/ml, 20 °C) de una mezcla etanol-agua de `abv_pct` % vol."""
    _, _, rho, abv = _mapas()
    return float(np.interp(min(max(abv_pct, 0.0), 100.0), abv, rho))


def fraccion_masica_por_abv(abv_pct: float) -> float:
    _, w, _, abv = _mapas()
    return float(np.interp(min(max(abv_pct, 0.0), 100.0), abv, w))


def masas_de_volumen(volumen_ml: float, abv_pct: float) -> Tuple[float, float]:
    """(g de etanol, g de agua) contenidos en `volumen_ml` a `abv_pct`."""
    rho = densidad_hidroalcoholica(abv_pct)
    m_total = volumen_ml * rho
    m_et = volumen_ml * abv_pct / 100.0 * DENSIDAD_ETANOL
    return m_et, max(m_total - m_et, 0.0)


def volumen_de_masas(m_etanol: float, m_agua: float) -> Tuple[float, float]:
    """(volumen ml, ABV %) de la fase hidroalcohólica con esas masas."""
    m = m_etanol + m_agua
    if m <= 0:
        return 0.0, 0.0
    w = m_etanol / m
    rho = densidad_por_fraccion_masica(w)
    v = m / rho
    return v, m_etanol / DENSIDAD_ETANOL / v * 100.0


# ---------------------------------------------------------------------
# Producto azucarado
# ---------------------------------------------------------------------
def densidad_producto(abv_pct: float, azucar_g_l: float) -> float:
    """Densidad esperada (g/ml, 20 °C) de un licor con ese ABV y azúcar."""
    s = azucar_g_l
    v_azucar = VOLUMEN_ESPECIFICO_SACAROSA * s
    v_h = 1000.0 - v_azucar
    if v_h <= 0:
        raise ValueError("Azúcar imposible: excede el volumen")
    abv_h = abv_pct * 1000.0 / v_h
    return (s + v_h * densidad_hidroalcoholica(abv_h)) / 1000.0


def azucar_desde_densidad(densidad: float, abv_pct: float) -> float:
    """Azúcar (g/L) estimado a partir de densidad medida y ABV real."""
    f = lambda s: densidad_producto(abv_pct, s) - densidad
    if f(0) > 0:
        return 0.0
    return float(brentq(f, 0.0, 1000.0 / VOLUMEN_ESPECIFICO_SACAROSA * 0.95))


def abv_desde_densidad(densidad: float, azucar_g_l: float) -> Optional[float]:
    """ABV real (%) a partir de densidad medida y azúcar conocida."""
    f = lambda a: densidad_producto(a, azucar_g_l) - densidad
    lo, hi = 0.0, 96.0 * (1000.0 - VOLUMEN_ESPECIFICO_SACAROSA * azucar_g_l) / 1000.0
    if f(lo) < 0 or f(hi) > 0:
        return None
    return float(brentq(f, lo, hi))


def abv_aparente(densidad: float) -> Optional[float]:
    """Lo que marcaría un alcohómetro (calibrado para etanol-agua) en el producto.

    En un licor con azúcar, el alcohómetro lee DE MENOS (el azúcar
    aumenta la densidad). La diferencia es la "obscuración".
    Devuelve None si la densidad supera la del agua (lectura < 0 %).
    """
    if densidad > DENSIDAD_AGUA:
        return None
    _, _, rho, abv = _mapas()
    return float(np.interp(densidad, rho[::-1], abv[::-1]))


def obscuracion(abv_real: float, azucar_g_l: float) -> Optional[float]:
    """Corrección (puntos de % vol) que hay que sumar a la lectura del alcohómetro."""
    ap = abv_aparente(densidad_producto(abv_real, azucar_g_l))
    return None if ap is None else abv_real - ap


# ---------------------------------------------------------------------
# Jarabes de sacarosa
# ---------------------------------------------------------------------
def densidad_relativa_por_brix(brix: float) -> float:
    return 1.0 + brix / (258.6 - (brix / 258.2) * 227.1)


def brix_por_densidad_relativa(sg: float) -> float:
    return float(brentq(lambda b: densidad_relativa_por_brix(b) - sg, 0.0, 85.0))


def azucar_g_por_ml_jarabe(brix: float) -> float:
    """Gramos de sacarosa por ml de jarabe de `brix` °Bx."""
    return brix / 100.0 * densidad_relativa_por_brix(brix) * DENSIDAD_AGUA


def brix_por_proporcion(partes_azucar: float, partes_agua: float) -> float:
    """°Bx de un jarabe hecho con esas partes EN PESO (ej. 2:1 -> 66,7)."""
    return partes_azucar / (partes_azucar + partes_agua) * 100.0


# ---------------------------------------------------------------------
# Mezcla directa (modelo "hacia adelante")
# ---------------------------------------------------------------------
@dataclass
class Liquido:
    """Un componente líquido o sólido de la mezcla."""

    nombre: str
    volumen_ml: float = 0.0
    abv_pct: float = 0.0
    azucar_g_l: float = 0.0  # azúcar disuelta en el propio líquido
    azucar_seca_g: float = 0.0  # para azúcar sólida (volumen_ml = 0)


@dataclass
class ResultadoMezcla:
    volumen_ml: float
    volumen_aditivo_ml: float
    abv_pct: float
    azucar_g_l: float
    densidad: float
    masa_g: float
    etanol_g: float
    agua_g: float
    azucar_g: float

    @property
    def contraccion_ml(self) -> float:
        return self.volumen_aditivo_ml - self.volumen_ml


def mezclar(componentes: Iterable[Liquido], contraccion: bool = True) -> ResultadoMezcla:
    """Volumen, ABV, azúcar y densidad de mezclar `componentes`."""
    m_et = m_ag = m_az = 0.0
    v_aditivo = 0.0
    et_vol_aditivo = 0.0
    for c in componentes:
        az = c.azucar_g_l * c.volumen_ml / 1000.0 + c.azucar_seca_g
        v_az_liq = VOLUMEN_ESPECIFICO_SACAROSA * c.azucar_g_l * c.volumen_ml / 1000.0
        v_h = max(c.volumen_ml - v_az_liq, 0.0)
        abv_h = c.abv_pct * c.volumen_ml / v_h if v_h > 0 else 0.0
        e, a = masas_de_volumen(v_h, min(abv_h, 100.0))
        m_et += e
        m_ag += a
        m_az += az
        v_aditivo += c.volumen_ml + VOLUMEN_ESPECIFICO_SACAROSA * c.azucar_seca_g
        et_vol_aditivo += c.volumen_ml * c.abv_pct / 100.0

    if contraccion:
        v_h, _ = volumen_de_masas(m_et, m_ag)
        v = v_h + VOLUMEN_ESPECIFICO_SACAROSA * m_az
    else:
        v = v_aditivo
    if v <= 0:
        return ResultadoMezcla(0, 0, 0, 0, 0, 0, 0, 0, 0)
    masa = m_et + m_ag + m_az
    abv = (m_et / DENSIDAD_ETANOL) / v * 100.0 if contraccion else et_vol_aditivo / v * 100.0
    return ResultadoMezcla(
        volumen_ml=v,
        volumen_aditivo_ml=v_aditivo,
        abv_pct=abv,
        azucar_g_l=m_az / v * 1000.0,
        densidad=masa / v,
        masa_g=masa,
        etanol_g=m_et,
        agua_g=m_ag,
        azucar_g=m_az,
    )


def dilucion(volumen_ml: float, abv_inicial: float, abv_final: float) -> float:
    """ml de agua a agregar para bajar `volumen_ml` de abv_inicial a abv_final (con contracción)."""
    if abv_final >= abv_inicial:
        return 0.0
    e, a = masas_de_volumen(volumen_ml, abv_inicial)

    def f(agua_ml):
        _, abv = volumen_de_masas(e, a + agua_ml * DENSIDAD_AGUA)
        return abv - abv_final

    return float(brentq(f, 0.0, volumen_ml * 100))
