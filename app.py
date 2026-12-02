"""
FernetOS 3 · punto de entrada.

    streamlit run app.py

Organiza la navegación en secciones. Los módulos clásicos (v2:
tinturas, curvas, ensamblajes por familia, micromezclas, pruebas A/B,
stock, configuración y torneo) siguen disponibles sin cambios en
"Módulos clásicos".
"""

import os
import sys

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
os.chdir(RAIZ)

import streamlit as st  # noqa: E402

paginas = {
    "FernetOS 3": [
        st.Page("paginas/inicio.py", title="Inicio", icon="🏠", default=True),
        st.Page("paginas/formulador_pro.py", title="Formulador Pro", icon="🧬"),
        st.Page("paginas/produccion_calidad.py", title="Producción y calidad", icon="🏭"),
        st.Page("paginas/laboratorio_sensorial.py", title="Laboratorio sensorial", icon="👅"),
        st.Page("paginas/preparacion_competencia.py", title="Preparación para competencia", icon="🏁"),
    ],
    "Módulos clásicos": [
        st.Page("app_clasico.py", title="Tinturas, curvas, ensamblaje y más", icon="🍸"),
        st.Page("paginas/documentacion.py", title="Documentación", icon="📚"),
    ],
}

st.navigation(paginas).run()
