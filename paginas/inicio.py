"""FernetOS 3 · Inicio: estado general y próximos pasos."""

import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import streamlit as st

from pro.ui import configurar_pagina, repo

configurar_pagina("Inicio", "🏠")

from pro import __version__, calidad  # noqa: E402
from pro.familias import catalogo  # noqa: E402

R = repo()
CAT = catalogo()
hoy = date.today()

st.title("🍸 FernetOS 3")
st.caption(f"Formulación, producción y validación sensorial de amari para competir · v{__version__}")

recetas = R.recetas()
versiones = R.versiones()
lotes = R.lotes()
sesiones = R.sesiones()
posts = R.postulaciones()

c = st.columns(5)
c[0].metric("Recetas", len(recetas), f"{len(versiones)} versiones", delta_color="off")
c[1].metric("Candidatas a competir", sum(v["estado"] in ("candidata", "competencia") for v in versiones))
en_reposo = [l for l in lotes if l["estado"] in ("elaborado", "en_reposo", "filtrado")]
c[2].metric("Lotes en proceso", len(en_reposo), f"{len(lotes)} en total", delta_color="off")
c[3].metric("Sesiones de cata", len(sesiones), f"{sum(s['n_respuestas'] for s in sesiones)} respuestas", delta_color="off")
proximas = [p for p in posts if p["estado"] == "preparando"]
c[4].metric("Concursos en preparación", len(proximas))

col1, col2 = st.columns([3, 2])
with col1:
    st.subheader("⏳ Lotes: reposo y calidad")
    if lotes:
        filas = []
        for l in lotes[:12]:
            fam = CAT.familia(l["familia"])
            v = R.version(l["version_id"])
            chk = calidad.evaluar_lote(l, v, fam, R.mediciones(l["id"]), hoy)
            dias = (hoy - calidad._fecha(l["fecha_elaboracion"])).days
            filas.append({"Lote": l["codigo"], "Producto": f"{l['receta']} v{l['numero']}", "Estado": l["estado"],
                          "Reposo": min(dias / max(fam.maduracion_min_dias, 1), 1.0),
                          "QC": calidad.ICONO[calidad.resumen_estado(chk)],
                          "Pendiente": ", ".join(ch.nombre for ch in chk if ch.estado in (calidad.FALLA, calidad.PENDIENTE))[:60]})
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch",
                     column_config={"Reposo": st.column_config.ProgressColumn(min_value=0, max_value=1, format="percent")})
    else:
        st.info("Todavía no hay lotes. Empezá por el Formulador Pro.")

with col2:
    st.subheader("🏁 Próximos concursos")
    if proximas:
        for p in proximas:
            lim = calidad._fecha(p["fecha_limite"])
            dias = (lim - hoy).days if lim else None
            st.markdown(f"**{p['concurso']}** · {p['categoria']}  \n"
                        f"{'🔴' if dias is not None and dias < 14 else '🟢'} {dias} días para el envío · {CAT.familia(p['familia']).nombre}")
    else:
        st.caption("Sin concursos en preparación.")

st.divider()
st.subheader("Flujo de trabajo recomendado")
pasos = [
    ("🧪", "Tinturas", "Macerá y registrá curvas en los módulos clásicos. Se importan solas como ingredientes."),
    ("🧬", "Formular", "Definí objetivo (ABV, azúcar, vino), dosis y mirá el perfil predicho. Optimizá y guardá versiones."),
    ("🏭", "Producir", "Creá el lote, pesá, cargá lo real y las mediciones de laboratorio. El QC te dice qué falta."),
    ("👅", "Catar", "Perfil descriptivo, triangular contra la versión anterior y simulacro de jurado con la rúbrica del concurso."),
    ("🔧", "Ajustar", "El micro-ajuste usa la cata para proponer la próxima versión. Calibrá el modelo con tus datos."),
    ("🏅", "Competir", "Checklist automático, puntaje estimado y dossier PDF antes del envío."),
]
cols = st.columns(len(pasos))
for col, (ic, t, d) in zip(cols, pasos):
    with col.container(border=True):
        st.markdown(f"### {ic}\n**{t}**")
        st.caption(d)

if not recetas:
    st.info("💡 ¿Querés ver todo funcionando con datos de ejemplo? Ejecutá `python inicializar_demo_pro.py` y recargá.")
