"""
Estadística sensorial: pruebas discriminativas (triangular, dúo-trío,
preferencia), perfil descriptivo (ANOVA muestra + panelista, Tukey),
desempeño de panelistas y estimación de puntaje de jurado.

Referencias metodológicas: ISO 4120 (triangular), ISO 10399 (dúo-trío),
ISO 5495 (comparación pareada), ISO 11132 (desempeño de panel).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd
from scipy import stats

P_AZAR = {"triangular": 1 / 3, "duo_trio": 1 / 2, "pareada": 1 / 2}


@dataclass
class ResultadoDiscriminativa:
    n: int
    aciertos: int
    p_azar: float
    p_valor: float
    minimo_para_significar: int
    significativa: bool
    proporcion_discriminadores: float  # pd estimado (Abbott)
    ic95_pd: tuple

    @property
    def conclusion(self) -> str:
        if self.significativa:
            return (f"Hay diferencia perceptible (p = {self.p_valor:.3f}). Aprox. "
                    f"{self.proporcion_discriminadores * 100:.0f}% del panel la detecta.")
        return (f"No se demostró diferencia (p = {self.p_valor:.3f}). Con {self.n} catadores "
                f"hacían falta ≥ {self.minimo_para_significar} aciertos.")


def minimo_aciertos(n: int, p_azar: float, alfa: float = 0.05) -> int:
    for k in range(n + 1):
        if stats.binom.sf(k - 1, n, p_azar) <= alfa:
            return k
    return n + 1


def prueba_discriminativa(n: int, aciertos: int, tipo: str = "triangular", alfa: float = 0.05) -> ResultadoDiscriminativa:
    p0 = P_AZAR[tipo]
    if n <= 0:
        raise ValueError("Se necesita al menos un catador")
    p = stats.binomtest(aciertos, n, p0, alternative="greater").pvalue
    pc = aciertos / n
    pd_ = max((pc - p0) / (1 - p0), 0.0)
    ci = stats.binomtest(aciertos, n).proportion_ci(0.95)
    ic = (max((ci.low - p0) / (1 - p0), 0.0), max((ci.high - p0) / (1 - p0), 0.0))
    kmin = minimo_aciertos(n, p0, alfa)
    return ResultadoDiscriminativa(n, aciertos, p0, float(p), kmin, p <= alfa, pd_, ic)


def panel_necesario(tipo: str = "triangular", pd: float = 0.3, alfa: float = 0.05, beta: float = 0.2, n_max: int = 300) -> Optional[int]:
    """Catadores necesarios para detectar una proporción de discriminadores `pd`
    con riesgo alfa (falso positivo) y beta (falso negativo)."""
    p0 = P_AZAR[tipo]
    p1 = pd + (1 - pd) * p0
    for n in range(3, n_max + 1):
        k = minimo_aciertos(n, p0, alfa)
        if k <= n and stats.binom.sf(k - 1, n, p1) >= 1 - beta:
            return n
    return None


def prueba_preferencia(votos_a: int, votos_b: int) -> Dict:
    n = votos_a + votos_b
    if n == 0:
        return {"n": 0, "p_valor": 1.0, "significativa": False, "ganador": None, "pct_a": 0.0}
    p = stats.binomtest(votos_a, n, 0.5, alternative="two-sided").pvalue
    ganador = None
    if p <= 0.05:
        ganador = "A" if votos_a > votos_b else "B"
    return {"n": n, "p_valor": float(p), "significativa": p <= 0.05, "ganador": ganador, "pct_a": votos_a / n * 100}


# ---------------------------------------------------------------------
# Perfil descriptivo
# ---------------------------------------------------------------------
def tabla_descriptiva(respuestas: List[Dict], atributos: Sequence[str]) -> pd.DataFrame:
    """Formato largo: panelista, muestra, replica, atributo, valor."""
    filas = []
    for r in respuestas:
        for a in atributos:
            v = r["atributos"].get(a)
            if v is not None and r.get("muestra_codigo"):
                filas.append({"panelista": r["panelista"], "muestra": r["muestra_codigo"],
                              "replica": r.get("replica", 1), "atributo": a, "valor": float(v)})
    return pd.DataFrame(filas, columns=["panelista", "muestra", "replica", "atributo", "valor"])


def medias_por_muestra(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    return df.pivot_table(index="muestra", columns="atributo", values="valor", aggfunc="mean")


def _f_test_muestra(sub: pd.DataFrame) -> tuple:
    """F y p del efecto muestra controlando panelista (modelo aditivo)."""
    if sub["muestra"].nunique() < 2 or len(sub) < 4:
        return np.nan, np.nan
    y = sub["valor"].to_numpy()
    Xp = pd.get_dummies(sub["panelista"], drop_first=False, dtype=float).to_numpy()
    Xm = pd.get_dummies(sub["muestra"], drop_first=True, dtype=float).to_numpy()
    X_red = Xp
    X_full = np.hstack([Xp, Xm])

    def rss(X):
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        return float(np.sum((y - X @ beta) ** 2)), np.linalg.matrix_rank(X)

    rss_r, k_r = rss(X_red)
    rss_f, k_f = rss(X_full)
    gl1 = k_f - k_r
    gl2 = len(y) - k_f
    if gl1 <= 0 or gl2 <= 0 or rss_f <= 1e-12:
        return (np.inf if rss_f <= 1e-12 and rss_r > 1e-12 else np.nan), (0.0 if rss_f <= 1e-12 and rss_r > 1e-12 else np.nan)
    F = ((rss_r - rss_f) / gl1) / (rss_f / gl2)
    return float(F), float(stats.f.sf(F, gl1, gl2))


def anova_atributos(df: pd.DataFrame) -> pd.DataFrame:
    """Por atributo: F y p del efecto muestra (descontando el efecto panelista)."""
    filas = []
    for a, sub in df.groupby("atributo"):
        F, p = _f_test_muestra(sub)
        filas.append({"atributo": a, "F": F, "p_valor": p,
                      "discrimina": bool(p <= 0.05) if p == p else False})
    return pd.DataFrame(filas)


def tukey_atributo(df: pd.DataFrame, atributo: str) -> Optional[pd.DataFrame]:
    """Comparaciones de a pares (Tukey HSD) sobre valores centrados por panelista."""
    sub = df[df["atributo"] == atributo].copy()
    if sub["muestra"].nunique() < 2:
        return None
    sub["centrado"] = sub["valor"] - sub.groupby("panelista")["valor"].transform("mean")
    muestras = sorted(sub["muestra"].unique())
    grupos = [sub.loc[sub["muestra"] == m, "centrado"].to_numpy() for m in muestras]
    if any(len(g) < 2 for g in grupos):
        return None
    res = stats.tukey_hsd(*grupos)
    filas = []
    for i in range(len(muestras)):
        for j in range(i + 1, len(muestras)):
            filas.append({"muestra_a": muestras[i], "muestra_b": muestras[j],
                          "diferencia": float(np.mean(grupos[i]) - np.mean(grupos[j])),
                          "p_valor": float(res.pvalue[i, j])})
    return pd.DataFrame(filas)


def desempeno_panelistas(df: pd.DataFrame) -> pd.DataFrame:
    """Repetibilidad, discriminación y concordancia de cada panelista."""
    if df.empty:
        return pd.DataFrame()
    panel = df.groupby(["muestra", "atributo"])["valor"].mean()
    filas = []
    for p, sub in df.groupby("panelista"):
        rep = sub.groupby(["muestra", "atributo"])["valor"].std().dropna()
        repetibilidad = float(rep.mean()) if len(rep) else np.nan
        Fs = []
        for a, s in sub.groupby("atributo"):
            gs = [g["valor"].to_numpy() for _, g in s.groupby("muestra")]
            if len(gs) >= 2 and all(len(g) >= 2 for g in gs):
                F, pv = stats.f_oneway(*gs)
                if np.isfinite(F):
                    Fs.append(pv)
        propio = sub.groupby(["muestra", "atributo"])["valor"].mean()
        otros = df[df["panelista"] != p].groupby(["muestra", "atributo"])["valor"].mean()
        comunes = propio.index.intersection(otros.index)
        conc = np.nan
        if len(comunes) >= 3 and propio[comunes].std() > 0 and otros[comunes].std() > 0:
            conc = float(np.corrcoef(propio[comunes], otros[comunes])[0, 1])
        sesgo = float((propio - panel.reindex(propio.index)).mean())
        filas.append({
            "panelista": p,
            "n_evaluaciones": int(len(sub)),
            "repetibilidad_sd": repetibilidad,
            "atributos_que_discrimina_pct": (np.mean([pv <= 0.05 for pv in Fs]) * 100) if Fs else np.nan,
            "concordancia_r": conc,
            "sesgo_medio": sesgo,
        })
    return pd.DataFrame(filas)


# ---------------------------------------------------------------------
# Simulacro de jurado
# ---------------------------------------------------------------------
def resumen_puntajes(puntajes: Sequence[float], umbrales: Dict[str, float], escala_max: float, n_jurado: int = 5) -> Dict:
    """Media, IC95 y probabilidad estimada de alcanzar cada medalla con un
    jurado de `n_jurado` personas (supone jurado parecido a tu panel)."""
    x = np.asarray([v for v in puntajes if v is not None], dtype=float)
    n = len(x)
    if n == 0:
        return {"n": 0}
    m = float(x.mean())
    sd = float(x.std(ddof=1)) if n > 1 else 0.0
    if n > 1:
        h = stats.t.ppf(0.975, n - 1) * sd / np.sqrt(n)
        ic = (m - h, m + h)
    else:
        ic = (m, m)
    sd_jurado = (sd / np.sqrt(n_jurado)) if sd > 0 else 1e-9
    sd_total = np.sqrt(sd_jurado ** 2 + (sd ** 2 / n if n > 1 else 0))
    probs = {}
    for medalla, frac in umbrales.items():
        thr = frac * escala_max
        probs[medalla] = float(stats.norm.sf(thr, loc=m, scale=max(sd_total, 1e-9)))
    medalla_esperada = next((k for k, f in sorted(umbrales.items(), key=lambda kv: -kv[1]) if m >= f * escala_max), None)
    return {"n": n, "media": m, "sd": sd, "ic95": ic, "prob_medalla": probs, "medalla_esperada": medalla_esperada}
