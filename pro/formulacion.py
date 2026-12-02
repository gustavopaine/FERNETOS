"""
Solver de fórmula (balance de masas) y costos.

Problema: dado un volumen final, un ABV y un azúcar objetivo, y un set de
ingredientes "fijos" (tinturas en ml/L, vino en % v/v, colorantes...),
calcular cuánto alcohol base, cuánta azúcar (seca o jarabe) y cuánta agua
poner para que el producto TERMINADO dé exactamente esos números -
contemplando la contracción alcohol-agua, el alcohol y el azúcar que ya
traen las tinturas y el vino.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional

from scipy.optimize import brentq

from pro import fisica
from pro.fisica import Liquido

TIPOS_INGREDIENTE = [
    "tintura",
    "vino",
    "jarabe",
    "colorante",
    "acido",
    "destilado",
    "otro",
]


@dataclass
class Ingrediente:
    """Un insumo dosificable (todo lo que no es alcohol base/agua/azúcar)."""

    id: str
    nombre: str
    tipo: str = "tintura"
    abv_pct: float = 70.0
    azucar_g_l: float = 0.0
    costo_por_litro: float = 0.0
    grupo: Optional[str] = None
    stock_ml: Optional[float] = None
    dosis_min_ml_l: float = 0.0
    dosis_max_ml_l: float = 60.0
    impacto: Dict[str, float] = field(default_factory=dict)  # a dosis_ref
    dosis_ref_ml_l: float = 10.0
    tintura_id: Optional[str] = None
    notas: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: Dict) -> "Ingrediente":
        campos = Ingrediente.__dataclass_fields__.keys()
        return Ingrediente(**{k: v for k, v in d.items() if k in campos})


@dataclass
class Insumos:
    """Insumos base y sus costos."""

    alcohol_abv: float = 96.0
    costo_alcohol_l: float = 0.0
    costo_azucar_kg: float = 0.0
    costo_agua_l: float = 0.0
    vino_abv: float = 12.0
    vino_azucar_g_l: float = 4.0
    costo_vino_l: float = 0.0
    forma_azucar: str = "seca"  # "seca" | "jarabe"
    jarabe_brix: float = 66.7
    costo_envase_unidad: float = 0.0  # botella + tapa + etiqueta
    volumen_envase_ml: float = 750.0


@dataclass
class Objetivo:
    volumen_l: float
    abv_pct: float
    azucar_g_l: float
    vino_pct: Optional[float] = None  # % v/v del producto final (familias vínicas)


@dataclass
class LineaFormula:
    componente: str
    rol: str
    volumen_ml: float
    masa_g: float
    abv_pct: float
    etanol_ml: float
    azucar_g: float
    costo: float
    ingrediente_id: Optional[str] = None
    dosis_ml_l: Optional[float] = None


@dataclass
class ResultadoFormula:
    objetivo: Objetivo
    lineas: List[LineaFormula]
    mezcla: fisica.ResultadoMezcla
    factible: bool
    avisos: List[str]
    contraccion_ml: float
    costo_total: float

    @property
    def costo_por_litro(self) -> float:
        return self.costo_total / self.objetivo.volumen_l if self.objetivo.volumen_l else 0.0

    def linea(self, rol: str) -> Optional[LineaFormula]:
        return next((l for l in self.lineas if l.rol == rol), None)

    def como_tabla(self) -> List[Dict]:
        return [asdict(l) for l in self.lineas]


def _masa(volumen_ml: float, abv: float, azucar_g_l: float) -> float:
    return fisica.mezclar([Liquido("x", volumen_ml, abv, azucar_g_l)]).masa_g


def resolver_formula(
    objetivo: Objetivo,
    ingredientes: List[Ingrediente],
    dosis_ml_l: Dict[str, float],
    insumos: Optional[Insumos] = None,
    contraccion: bool = True,
) -> ResultadoFormula:
    """Calcula alcohol base, azúcar y agua para cumplir el objetivo."""
    ins = insumos or Insumos()
    vf = objetivo.volumen_l * 1000.0
    avisos: List[str] = []
    por_id = {i.id: i for i in ingredientes}

    fijos: List[tuple] = []  # (Liquido, LineaFormula)
    for iid, dosis in dosis_ml_l.items():
        if dosis <= 0:
            continue
        ing = por_id.get(iid)
        if ing is None:
            avisos.append(f"Ingrediente desconocido '{iid}' ignorado.")
            continue
        v = dosis * vf / 1000.0
        if ing.stock_ml is not None and v > ing.stock_ml + 1e-6:
            avisos.append(
                f"Stock insuficiente de {ing.nombre}: necesitás {v:,.0f} ml, hay {ing.stock_ml:,.0f} ml."
            )
        liq = Liquido(ing.nombre, v, ing.abv_pct, ing.azucar_g_l)
        fijos.append(
            (
                liq,
                LineaFormula(
                    ing.nombre, ing.tipo, v, _masa(v, ing.abv_pct, ing.azucar_g_l),
                    ing.abv_pct, v * ing.abv_pct / 100.0, ing.azucar_g_l * v / 1000.0,
                    ing.costo_por_litro * v / 1000.0, ing.id, dosis,
                ),
            )
        )

    if objetivo.vino_pct:
        v = objetivo.vino_pct / 100.0 * vf
        liq = Liquido("Vino base", v, ins.vino_abv, ins.vino_azucar_g_l)
        fijos.append(
            (
                liq,
                LineaFormula(
                    "Vino base", "vino_base", v, _masa(v, ins.vino_abv, ins.vino_azucar_g_l),
                    ins.vino_abv, v * ins.vino_abv / 100.0, ins.vino_azucar_g_l * v / 1000.0,
                    ins.costo_vino_l * v / 1000.0, None, objetivo.vino_pct * 10.0,
                ),
            )
        )

    factible = True
    etanol_fijo = sum(l.etanol_ml for _, l in fijos)
    azucar_fija = sum(l.azucar_g for _, l in fijos)

    etanol_necesario = objetivo.abv_pct / 100.0 * vf - etanol_fijo
    if etanol_necesario < -1e-6:
        factible = False
        avisos.append(
            "Los ingredientes fijos ya superan el ABV objetivo "
            f"(aportan {etanol_fijo / vf * 100:.1f} % vol). Bajá dosis o subí el ABV."
        )
    etanol_necesario = max(etanol_necesario, 0.0)
    v_alc = etanol_necesario / (ins.alcohol_abv / 100.0)

    azucar_necesaria = objetivo.azucar_g_l * vf / 1000.0 - azucar_fija
    if azucar_necesaria < -1e-6:
        factible = False
        avisos.append(
            "Los ingredientes fijos ya superan el azúcar objetivo "
            f"(aportan {azucar_fija / vf * 1000:.0f} g/L)."
        )
    azucar_necesaria = max(azucar_necesaria, 0.0)

    liquidos = [l for l, _ in fijos]
    lineas = [ln for _, ln in fijos]

    liq_alc = Liquido("Alcohol base", v_alc, ins.alcohol_abv)
    liquidos.append(liq_alc)
    lineas.append(
        LineaFormula(
            f"Alcohol {ins.alcohol_abv:g}%", "alcohol_base", v_alc,
            _masa(v_alc, ins.alcohol_abv, 0), ins.alcohol_abv, etanol_necesario, 0.0,
            ins.costo_alcohol_l * v_alc / 1000.0,
        )
    )

    if ins.forma_azucar == "jarabe" and azucar_necesaria > 0:
        g_ml = fisica.azucar_g_por_ml_jarabe(ins.jarabe_brix)
        v_jar = azucar_necesaria / g_ml
        az_g_l = g_ml * 1000.0
        liq_az = Liquido("Jarabe", v_jar, 0.0, az_g_l)
        lineas.append(
            LineaFormula(
                f"Jarabe {ins.jarabe_brix:.1f} °Bx", "azucar", v_jar, _masa(v_jar, 0, az_g_l), 0.0, 0.0,
                azucar_necesaria, ins.costo_azucar_kg * azucar_necesaria / 1000.0,
            )
        )
    else:
        liq_az = Liquido("Azúcar", 0.0, 0.0, 0.0, azucar_necesaria)
        lineas.append(
            LineaFormula(
                "Azúcar (sacarosa)", "azucar", fisica.VOLUMEN_ESPECIFICO_SACAROSA * azucar_necesaria,
                azucar_necesaria, 0.0, 0.0, azucar_necesaria,
                ins.costo_azucar_kg * azucar_necesaria / 1000.0,
            )
        )
    liquidos.append(liq_az)

    def volumen_con_agua(agua_ml: float) -> float:
        return fisica.mezclar(liquidos + [Liquido("Agua", agua_ml)], contraccion).volumen_ml

    if volumen_con_agua(0.0) > vf + 1e-6:
        factible = False
        agua = 0.0
        avisos.append(
            "No entra: los ingredientes sin agua ya superan el volumen objetivo. "
            "Usá alcohol de mayor graduación, jarabe más concentrado o menos tintura."
        )
    else:
        agua = brentq(lambda a: volumen_con_agua(a) - vf, 0.0, vf * 2)

    lineas.append(
        LineaFormula(
            "Agua", "agua", agua, agua * fisica.DENSIDAD_AGUA, 0.0, 0.0, 0.0,
            ins.costo_agua_l * agua / 1000.0,
        )
    )
    mezcla = fisica.mezclar(liquidos + [Liquido("Agua", agua)], contraccion)
    contraccion_ml = mezcla.volumen_aditivo_ml - mezcla.volumen_ml

    costo_liquido = sum(l.costo for l in lineas)
    n_env = vf / ins.volumen_envase_ml if ins.volumen_envase_ml else 0
    costo_total = costo_liquido + n_env * ins.costo_envase_unidad
    if n_env and ins.costo_envase_unidad:
        lineas.append(
            LineaFormula(
                f"Envases {ins.volumen_envase_ml:g} ml", "envase", 0.0, 0.0, 0.0, 0.0, 0.0,
                n_env * ins.costo_envase_unidad,
            )
        )

    return ResultadoFormula(
        objetivo=objetivo,
        lineas=lineas,
        mezcla=mezcla,
        factible=factible,
        avisos=avisos,
        contraccion_ml=contraccion_ml,
        costo_total=costo_total,
    )


def validar_contra_familia(objetivo: Objetivo, familia) -> List[str]:
    """Avisos si el objetivo cae fuera de los rangos de la familia."""
    avisos = []
    if not familia.abv.contiene(objetivo.abv_pct):
        avisos.append(
            f"ABV {objetivo.abv_pct:.1f}% fuera del rango de {familia.nombre} "
            f"({familia.abv.min:g}–{familia.abv.max:g}%)."
        )
    if not familia.azucar_g_l.contiene(objetivo.azucar_g_l):
        avisos.append(
            f"Azúcar {objetivo.azucar_g_l:.0f} g/L fuera del rango de {familia.nombre} "
            f"({familia.azucar_g_l.min:g}–{familia.azucar_g_l.max:g} g/L)."
        )
    if familia.es_vinica:
        if not objetivo.vino_pct:
            avisos.append(f"{familia.nombre} es de base vínica: falta el % de vino.")
        elif familia.vino_pct and not familia.vino_pct.contiene(objetivo.vino_pct):
            avisos.append(
                f"Vino {objetivo.vino_pct:.0f}% fuera del rango "
                f"({familia.vino_pct.min:g}–{familia.vino_pct.max:g}%)."
            )
    return avisos


def escalar_dosis(dosis_ml_l: Dict[str, float], volumen_l: float) -> Dict[str, float]:
    """ml absolutos de cada ingrediente para un lote de `volumen_l`."""
    return {k: v * volumen_l for k, v in dosis_ml_l.items()}


def margen(costo_por_litro: float, precio_botella: float, volumen_envase_ml: float, costo_envase: float = 0.0) -> Dict[str, float]:
    costo_botella = costo_por_litro * volumen_envase_ml / 1000.0 + costo_envase
    m = precio_botella - costo_botella
    return {
        "costo_botella": costo_botella,
        "margen_botella": m,
        "margen_pct": (m / precio_botella * 100.0) if precio_botella else 0.0,
    }
