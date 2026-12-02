"""
Modelo sensorial predictivo, optimizador de dosis y calibración.

Modelo (deliberadamente simple y transparente, para que el formulador
entienda qué hace):

    atributo_j = base_j(azúcar, ABV, vino) + Σ_i impacto_ij · (dosis_i / ref_i) ^ n

- `impacto_ij` es cuánto sube el atributo j con la tintura i a su dosis
  de referencia (por defecto, 10 ml/L). Arranca con los priores por
  grupo funcional del YAML y se CALIBRA con tus propias catas.
- n = 0,7 (ley de Stevens: la percepción crece menos que lineal con la
  concentración; para amargos se reportan exponentes entre 0,6 y 1).
- El azúcar suprime el amargor percibido (factor 1 − 0,04·dulzor).

Es una herramienta para orientar la búsqueda y priorizar qué probar,
no un reemplazo de la cata: siempre validar con panel.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np
from scipy.optimize import minimize, nnls

from pro.formulacion import Ingrediente

EXPONENTE = 0.7
K_DULZOR = 180.0  # g/L de azúcar que dan dulzor 5
SUPRESION_AMARGOR = 0.04


@dataclass
class Contexto:
    azucar_g_l: float
    abv_pct: float
    vino_pct: float = 0.0


def perfil_base(ctx: Contexto, atributos: Sequence[str]) -> Dict[str, float]:
    s, a, v = ctx.azucar_g_l, ctx.abv_pct, ctx.vino_pct or 0.0
    base = {k: 0.0 for k in atributos}
    base["dulzor"] = 10.0 * s / (s + K_DULZOR) if s > 0 else 0.0
    base["calidez"] = 10.0 * a / (a + 30.0) if a > 0 else 0.0
    base["cuerpo"] = 2.0 + 4.0 * s / (s + 200.0) + a / 20.0
    base["vinoso"] = 8.0 * v / 100.0
    return {k: base.get(k, 0.0) for k in atributos}


def _factor_supresion(dulzor: float) -> float:
    return max(1.0 - SUPRESION_AMARGOR * dulzor, 0.3)


def _features(ingredientes: Sequence[Ingrediente], dosis: Sequence[float]) -> np.ndarray:
    return np.array(
        [
            (max(d, 0.0) / (ing.dosis_ref_ml_l or 10.0)) ** EXPONENTE
            for ing, d in zip(ingredientes, dosis)
        ]
    )


def _matriz_impacto(ingredientes: Sequence[Ingrediente], atributos: Sequence[str]) -> np.ndarray:
    return np.array([[ing.impacto.get(a, 0.0) for a in atributos] for ing in ingredientes])


def predecir(
    ingredientes: Sequence[Ingrediente],
    dosis_ml_l: Dict[str, float],
    ctx: Contexto,
    atributos: Sequence[str],
    recortar: bool = True,
) -> Dict[str, float]:
    ings = list(ingredientes)
    d = [dosis_ml_l.get(i.id, 0.0) for i in ings]
    vec = _predecir_vec(ings, d, ctx, atributos)
    if recortar:
        vec = np.clip(vec, 0.0, 10.0)
    return dict(zip(atributos, map(float, vec)))


def _predecir_vec(ings, d, ctx, atributos) -> np.ndarray:
    base = perfil_base(ctx, atributos)
    vec = np.array([base[a] for a in atributos])
    if ings:
        vec = vec + _features(ings, d) @ _matriz_impacto(ings, atributos)
    if "amargor" in atributos:
        j = list(atributos).index("amargor")
        dulzor = vec[list(atributos).index("dulzor")] if "dulzor" in atributos else 0.0
        vec[j] = vec[j] * _factor_supresion(dulzor)
    return vec


def indice_ajuste(
    perfil: Dict[str, float], objetivo: Dict[str, float], pesos: Optional[Dict[str, float]] = None
) -> float:
    """0-100: 100 = idéntico al objetivo; 0 = error medio de 10 puntos."""
    pesos = pesos or {}
    num = den = 0.0
    for a, t in objetivo.items():
        w = float(pesos.get(a, 1.0))
        num += w * (perfil.get(a, 0.0) - t) ** 2
        den += w
    if den == 0:
        return 100.0
    rmse = (num / den) ** 0.5
    return max(0.0, 100.0 * (1.0 - rmse / 10.0))


def brechas(perfil: Dict[str, float], objetivo: Dict[str, float]) -> List[Tuple[str, float]]:
    """Diferencias (perfil − objetivo) ordenadas por magnitud."""
    return sorted(
        ((a, perfil.get(a, 0.0) - t) for a, t in objetivo.items()),
        key=lambda x: -abs(x[1]),
    )


def sensibilidad(
    ingredientes: Sequence[Ingrediente],
    dosis_ml_l: Dict[str, float],
    ctx: Contexto,
    atributos: Sequence[str],
    paso_ml_l: float = 1.0,
) -> Dict[str, Dict[str, float]]:
    """Cambio de cada atributo por +paso ml/L de cada ingrediente."""
    base = predecir(ingredientes, dosis_ml_l, ctx, atributos, recortar=False)
    out = {}
    for ing in ingredientes:
        d2 = dict(dosis_ml_l)
        d2[ing.id] = d2.get(ing.id, 0.0) + paso_ml_l
        p = predecir(ingredientes, d2, ctx, atributos, recortar=False)
        out[ing.id] = {a: p[a] - base[a] for a in atributos}
    return out


@dataclass
class ResultadoOptimizacion:
    dosis_ml_l: Dict[str, float]
    azucar_g_l: float
    perfil: Dict[str, float]
    ajuste: float
    costo_tinturas_l: float
    exito: bool
    mensaje: str


def optimizar(
    ingredientes: Sequence[Ingrediente],
    objetivo: Dict[str, float],
    ctx: Contexto,
    pesos: Optional[Dict[str, float]] = None,
    dosis_inicial: Optional[Dict[str, float]] = None,
    volumen_l: Optional[float] = None,
    peso_costo: float = 0.0,
    peso_cambio: float = 0.0,
    fijos: Optional[Set[str]] = None,
    optimizar_azucar: bool = False,
    rango_azucar: Optional[Tuple[float, float]] = None,
) -> ResultadoOptimizacion:
    """Busca las dosis (ml/L) que acercan la predicción al perfil objetivo.

    - `peso_costo`: penaliza el costo de tinturas por litro (0 = ignorar).
    - `peso_cambio`: penaliza alejarse de `dosis_inicial` (micro-ajuste:
      útil para corregir una versión que ya funciona sin reinventarla).
    - `fijos`: ids cuyas dosis no se tocan.
    - Respeta dosis mín./máx. de cada ingrediente y el stock disponible
      para `volumen_l`.
    """
    atributos = list(objetivo.keys())
    if not atributos:
        raise ValueError("El perfil objetivo está vacío: no hay atributos para optimizar.")
    pesos = pesos or {}
    fijos = fijos or set()
    ings = list(ingredientes)
    d0 = dosis_inicial or {}
    w = np.array([float(pesos.get(a, 1.0)) for a in atributos])
    t = np.array([objetivo[a] for a in atributos])

    libres = [i for i in ings if i.id not in fijos]
    bounds = []
    x0 = []
    for ing in libres:
        hi = ing.dosis_max_ml_l
        if volumen_l and ing.stock_ml is not None:
            hi = min(hi, ing.stock_ml / volumen_l)
        lo = min(ing.dosis_min_ml_l, hi)
        bounds.append((lo, hi))
        x0.append(min(max(d0.get(ing.id, (lo + hi) / 4 if hi > 0 else 0.0), lo), hi))
    if optimizar_azucar:
        lo_s, hi_s = rango_azucar or (0.0, 400.0)
        bounds.append((lo_s, hi_s))
        x0.append(min(max(ctx.azucar_g_l, lo_s), hi_s))

    escala_costo = max((i.costo_por_litro for i in ings), default=0.0) or 1.0

    def armar(x):
        dosis = {i.id: d0.get(i.id, 0.0) for i in ings if i.id in fijos}
        for ing, v in zip(libres, x[: len(libres)]):
            dosis[ing.id] = float(v)
        az = float(x[-1]) if optimizar_azucar else ctx.azucar_g_l
        return dosis, az

    def f(x):
        dosis, az = armar(x)
        c = Contexto(az, ctx.abv_pct, ctx.vino_pct)
        pred = _predecir_vec(ings, [dosis.get(i.id, 0.0) for i in ings], c, atributos)
        pred = np.clip(pred, 0, 10)
        err = float(np.sum(w * (pred - t) ** 2) / w.sum())
        if peso_costo:
            costo = sum(dosis[i.id] * i.costo_por_litro / 1000.0 for i in ings)
            err += peso_costo * costo / escala_costo
        if peso_cambio:
            err += peso_cambio * sum(
                ((dosis[i.id] - d0.get(i.id, 0.0)) / (i.dosis_ref_ml_l or 10.0)) ** 2 for i in libres
            )
        return err

    if not x0:
        dosis, az = armar(np.array([]))
        res_msg, ok = "Nada para optimizar (todo fijo).", True
    else:
        mejor = None
        semillas = [np.array(x0)]
        rng = np.random.default_rng(7)
        for _ in range(6):
            semillas.append(np.array([rng.uniform(lo, hi) for lo, hi in bounds]))
        for s in semillas:
            r = minimize(f, s, method="L-BFGS-B", bounds=bounds)
            if mejor is None or r.fun < mejor.fun:
                mejor = r
        dosis, az = armar(mejor.x)
        res_msg, ok = str(mejor.message), bool(mejor.success)

    c = Contexto(az, ctx.abv_pct, ctx.vino_pct)
    perfil = predecir(ings, dosis, c, atributos)
    return ResultadoOptimizacion(
        dosis_ml_l={k: round(v, 2) for k, v in dosis.items()},
        azucar_g_l=az,
        perfil=perfil,
        ajuste=indice_ajuste(perfil, objetivo, pesos),
        costo_tinturas_l=sum(dosis.get(i.id, 0.0) * i.costo_por_litro / 1000.0 for i in ings),
        exito=ok,
        mensaje=res_msg,
    )


# ---------------------------------------------------------------------
# Calibración con datos de cata
# ---------------------------------------------------------------------
@dataclass
class Observacion:
    dosis_ml_l: Dict[str, float]
    ctx: Contexto
    perfil_medido: Dict[str, float]


@dataclass
class ResultadoCalibracion:
    impactos: Dict[str, Dict[str, float]]  # ingrediente_id -> atributo -> impacto
    r2: Dict[str, Optional[float]]
    error_medio_antes: float
    error_medio_despues: float
    n_observaciones: int


def calibrar(
    ingredientes: Sequence[Ingrediente],
    observaciones: Iterable[Observacion],
    atributos: Sequence[str],
    fuerza_prior: float = 1.0,
) -> ResultadoCalibracion:
    """Ajusta `impacto` de cada ingrediente a tus catas (mínimos cuadrados
    no negativos con regularización hacia los priores).

    `fuerza_prior` alto = confiar más en los priores (pocos datos); bajo
    = confiar más en las catas. Con pocas observaciones, los impactos se
    mueven poco: es lo esperable y evita sobreajuste.
    """
    ings = list(ingredientes)
    obs = list(observaciones)
    n = len(ings)
    impactos = {i.id: dict(i.impacto) for i in ings}
    r2: Dict[str, Optional[float]] = {}
    if not obs or not ings:
        return ResultadoCalibracion(impactos, {a: None for a in atributos}, 0.0, 0.0, len(obs))

    X = np.array([_features(ings, [o.dosis_ml_l.get(i.id, 0.0) for i in ings]) for o in obs])

    def error_medio(imp):
        errs = []
        for o in obs:
            tmp = [
                Ingrediente(**{**i.to_dict(), "impacto": imp[i.id]}) for i in ings
            ]
            p = predecir(tmp, o.dosis_ml_l, o.ctx, atributos)
            errs += [abs(p[a] - o.perfil_medido[a]) for a in atributos if a in o.perfil_medido]
        return float(np.mean(errs)) if errs else 0.0

    antes = error_medio(impactos)
    for j, a in enumerate(atributos):
        filas = [k for k, o in enumerate(obs) if a in o.perfil_medido]
        if not filas:
            r2[a] = None
            continue
        y = []
        for k in filas:
            o = obs[k]
            base = perfil_base(o.ctx, atributos)
            medido = o.perfil_medido[a]
            if a == "amargor":
                dul = o.perfil_medido.get("dulzor", base.get("dulzor", 0.0))
                medido = medido / _factor_supresion(dul)
            y.append(medido - base[a])
        y = np.array(y)
        Xa = X[filas]
        b0 = np.array([i.impacto.get(a, 0.0) for i in ings])
        lam = np.sqrt(fuerza_prior)
        A = np.vstack([Xa, lam * np.eye(n)])
        bb = np.concatenate([y, lam * b0])
        b, _ = nnls(A, bb)
        for i, v in zip(ings, b):
            if v > 1e-6 or a in impactos[i.id]:
                impactos[i.id][a] = round(float(v), 3)
        pred = Xa @ b
        ss_tot = float(np.sum((y - y.mean()) ** 2))
        r2[a] = (1 - float(np.sum((y - pred) ** 2)) / ss_tot) if ss_tot > 1e-9 else None

    return ResultadoCalibracion(impactos, r2, antes, error_medio(impactos), len(obs))
