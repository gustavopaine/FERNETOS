"""
Catálogo de familias Pro, leído de config/familias_pro.yaml.

Cada familia es un dato (no un `if familia == ...` en el código): rangos
de ABV/azúcar/vino, pH, perfil sensorial objetivo, pesos por atributo,
tolerancias y modos de servicio. Agregar una familia nueva = agregar un
bloque al YAML.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, List, Optional

import yaml

_RUTA_DEFAULT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "config",
    "familias_pro.yaml",
)


@dataclass(frozen=True)
class Rango:
    min: float
    max: float
    default: Optional[float] = None

    def contiene(self, valor: float) -> bool:
        return self.min <= valor <= self.max

    def clamp(self, valor: float) -> float:
        return max(self.min, min(self.max, valor))


@dataclass
class FamiliaPro:
    clave: str
    nombre: str
    base: str  # "destilado" | "vinica"
    abv: Rango
    azucar_g_l: Rango
    vino_pct: Optional[Rango]
    ph: Optional[Rango]
    turbidez_max_ntu: Optional[float]
    color_objetivo: str
    maduracion_min_dias: int
    modos_servicio: List[str]
    tolerancias: Dict[str, float]
    perfil_objetivo: Dict[str, float]
    pesos_atributos: Dict[str, float] = field(default_factory=dict)

    @property
    def es_vinica(self) -> bool:
        return self.base == "vinica"

    def peso(self, atributo: str) -> float:
        return float(self.pesos_atributos.get(atributo, 1.0))


@dataclass
class Rubrica:
    clave: str
    nombre: str
    escala_max: float
    criterios: Dict[str, Dict]  # clave -> {nombre, peso}

    def puntaje(self, valores: Dict[str, float]) -> float:
        """Puntaje ponderado en la escala de la rúbrica."""
        total_peso = sum(c["peso"] for c in self.criterios.values())
        return sum(
            float(valores.get(k, 0.0)) * c["peso"] for k, c in self.criterios.items()
        ) / total_peso


@dataclass
class CatalogoPro:
    atributos: Dict[str, Dict]
    familias: Dict[str, FamiliaPro]
    impacto_por_grupo: Dict[str, Dict[str, float]]
    dosis_ref_ml_l: float
    rubricas: Dict[str, Rubrica]
    medallas: Dict[str, float]

    @property
    def claves_atributos(self) -> List[str]:
        return list(self.atributos.keys())

    def nombre_atributo(self, clave: str) -> str:
        return self.atributos.get(clave, {}).get("nombre", clave)

    def familia(self, clave: str) -> FamiliaPro:
        if clave not in self.familias:
            raise KeyError(
                f"Familia desconocida '{clave}'. Válidas: {sorted(self.familias)}"
            )
        return self.familias[clave]

    def impacto_grupo(self, grupo: Optional[str]) -> Dict[str, float]:
        return dict(self.impacto_por_grupo.get(grupo or "experimental", {}))


def _rango(d) -> Optional[Rango]:
    if not d:
        return None
    return Rango(float(d["min"]), float(d["max"]), d.get("default"))


def cargar_catalogo(ruta: str = _RUTA_DEFAULT) -> CatalogoPro:
    with open(ruta, encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    atributos = raw["atributos"]
    familias = {}
    for clave, f in raw["familias"].items():
        perfil = {a: float(f.get("perfil_objetivo", {}).get(a, 0.0)) for a in atributos}
        familias[clave] = FamiliaPro(
            clave=clave,
            nombre=f["nombre"],
            base=f.get("base", "destilado"),
            abv=_rango(f["abv"]),
            azucar_g_l=_rango(f["azucar_g_l"]),
            vino_pct=_rango(f.get("vino_pct")),
            ph=_rango(f.get("ph")),
            turbidez_max_ntu=f.get("turbidez_max_ntu"),
            color_objetivo=f.get("color_objetivo", ""),
            maduracion_min_dias=int(f.get("maduracion_min_dias", 0)),
            modos_servicio=list(f.get("modos_servicio", [])),
            tolerancias={k: float(v) for k, v in f.get("tolerancias", {}).items()},
            perfil_objetivo=perfil,
            pesos_atributos=f.get("pesos_atributos", {}) or {},
        )

    impacto_raw = dict(raw.get("impacto_por_grupo", {}))
    dosis_ref = float(impacto_raw.pop("dosis_ref_ml_l", 10.0))
    impacto = {g: {k: float(v) for k, v in (d or {}).items()} for g, d in impacto_raw.items()}

    rubricas = {
        k: Rubrica(k, r["nombre"], float(r["escala_max"]), r["criterios"])
        for k, r in raw.get("rubricas", {}).items()
    }
    return CatalogoPro(
        atributos=atributos,
        familias=familias,
        impacto_por_grupo=impacto,
        dosis_ref_ml_l=dosis_ref,
        rubricas=rubricas,
        medallas=raw.get("medallas", {"oro": 0.9, "plata": 0.8, "bronce": 0.7}),
    )


@lru_cache(maxsize=1)
def catalogo() -> CatalogoPro:
    """Catálogo por defecto (cacheado)."""
    return cargar_catalogo()
