"""
Utilidades de interfaz compartidas por las páginas Pro (Streamlit).
"""

from __future__ import annotations

import os
import random
import sys
from typing import Dict, Iterable, List, Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from modules.core.db_manager import DatabaseManager  # noqa: E402
from pro.calidad import ICONO, Chequeo  # noqa: E402
from pro.familias import catalogo  # noqa: E402
from pro.repositorio import RepoPro  # noqa: E402

PALETA = ["#7a2e12", "#2f6f4f", "#c48a1a", "#3d5a80", "#9b2c5a", "#5c4b8a", "#8a8a3d"]

CSS = """
<style>
div[data-testid="stMetricValue"] { font-size: 1.55rem; }
.fo-chip { display:inline-block; padding:2px 10px; border-radius:12px; font-size:0.8rem;
           background:#f3e9df; color:#5a2a12; margin-right:6px; }
.fo-hint { color:#7b6a5d; font-size:0.85rem; }
</style>
"""


def configurar_pagina(titulo: str, icono: str) -> None:
    st.set_page_config(page_title=f"{titulo} · FernetOS 3", page_icon=icono, layout="wide")
    os.chdir(RAIZ)
    st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource
def _repo_cacheado(db_path: str) -> RepoPro:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    db = DatabaseManager(db_path=db_path, schema_path=os.path.join(RAIZ, "data", "schema", "schema.sql"))
    repo = RepoPro(db)
    repo.sincronizar_tinturas()
    return repo


def repo() -> RepoPro:
    return _repo_cacheado(os.environ.get("FERNETOS_DB", os.path.join(RAIZ, "data", "fernetos.db")))


def selector_familia(etiqueta: str = "Familia", key: str = "familia_pro") -> str:
    cat = catalogo()
    claves = list(cat.familias)
    actual = st.session_state.get("familia_global", claves[0])
    sel = st.selectbox(
        etiqueta, claves, index=claves.index(actual) if actual in claves else 0,
        format_func=lambda k: cat.familias[k].nombre, key=key,
    )
    st.session_state["familia_global"] = sel
    return sel


def radar(perfiles: Dict[str, Dict[str, float]], atributos: Optional[List[str]] = None,
          titulo: str = "", alto: int = 430) -> go.Figure:
    cat = catalogo()
    atributos = atributos or cat.claves_atributos
    etiquetas = [cat.nombre_atributo(a) for a in atributos]
    fig = go.Figure()
    for i, (nombre, p) in enumerate(perfiles.items()):
        vals = [p.get(a, 0.0) for a in atributos]
        dash = "dash" if nombre.lower().startswith("objetivo") else "solid"
        fig.add_trace(go.Scatterpolar(
            r=vals + vals[:1], theta=etiquetas + etiquetas[:1], name=nombre,
            line=dict(color=PALETA[i % len(PALETA)], dash=dash, width=2.5 if dash == "solid" else 2),
            fill="toself" if i == 0 and dash == "solid" else None, opacity=0.85,
        ))
    fig.update_layout(
        polar=dict(radialaxis=dict(range=[0, 10], tickvals=[2, 4, 6, 8, 10])),
        height=alto, margin=dict(l=85, r=85, t=40 if titulo else 20, b=20),
        title=titulo or None, legend=dict(orientation="h", y=-0.08),
    )
    return fig


def tabla_chequeos(chequeos: Iterable[Chequeo]) -> pd.DataFrame:
    return pd.DataFrame(
        [{"": ICONO[c.estado], "Control": c.nombre, "Valor": c.valor, "Esperado": c.esperado, "Detalle": c.detalle}
         for c in chequeos]
    )


def codigo_ciego(existentes: Iterable[str] = ()) -> str:
    usados = set(existentes)
    while True:
        c = str(random.randint(101, 989))
        if c not in usados and len(set(c)) > 1:
            return c


def orden_servicio(codigos: List[str], panelistas: List[str], semilla: int = 0) -> pd.DataFrame:
    """Orden de servicio balanceado (rotación tipo cuadrado latino +
    aleatorización por sesión) para neutralizar el efecto de orden."""
    rng = random.Random(semilla)
    base = codigos[:]
    rng.shuffle(base)
    n = len(base)
    filas = []
    for i, p in enumerate(panelistas):
        k = i % n if n else 0
        orden = base[k:] + base[:k]
        if (i // max(n, 1)) % 2 == 1:
            orden = orden[::-1]
        filas.append({"Panelista": p, **{f"{j + 1}°": c for j, c in enumerate(orden)}})
    return pd.DataFrame(filas)


def nombre_version(v: Dict) -> str:
    return f"{v['receta']} · v{v['numero']} ({v['estado']})"


def nombre_lote(l: Dict) -> str:
    return f"{l['codigo']} · {l['receta']} v{l['numero']} · {l['volumen_l']:g} L · {l['estado']}"


def aviso_vacio(texto: str) -> None:
    st.info(texto, icon="ℹ️")
