"""
Carga datos de DEMOSTRACIÓN para FernetOS 3 (capa Pro): ingredientes,
una receta de fernet con dos versiones, lotes con mediciones, sesiones
de cata (descriptiva, triangular y simulacro de jurado) y una
postulación a un concurso de ejemplo.

Uso:
    python inicializar_demo_pro.py                 # usa data/fernetos.db
    python inicializar_demo_pro.py --db otra.db

Todo lo creado lleva "(demo)" en el nombre para que sea fácil de
identificar. No modifica tus tinturas ni tus recetas existentes.
"""

import argparse
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules.core.db_manager import DatabaseManager  # noqa: E402
from pro import fisica  # noqa: E402
from pro.familias import catalogo  # noqa: E402
from pro.formulacion import Ingrediente, Insumos, Objetivo, resolver_formula  # noqa: E402
from pro.modelo_sensorial import Contexto, predecir  # noqa: E402
from pro.repositorio import RepoPro  # noqa: E402

DEMO_INGREDIENTES = [
    ("D-AMA", "Amargos estructurales (demo)", "amargos_estructurales", 70, 24000, 5, 40),
    ("D-ARO", "Aromática menta-manzanilla (demo)", "aromatica_alta", 70, 18000, 3, 35),
    ("D-ESP", "Especias cálidas (demo)", "especias_calidas", 70, 21000, 2, 25),
    ("D-CIT", "Cítricos (demo)", "citricos", 70, 9000, 0, 25),
    ("D-COR", "Regaliz-azafrán (demo)", "correctivos", 60, 35000, 0, 12),
    ("D-RAI", "Raíz de angélica (demo)", "raices_aromaticas", 70, 16000, 0, 20),
    ("D-NAR", "Naranja amarga (demo)", "citricos_amargos", 70, 8000, 0, 40),
    ("D-QUI", "Quina-genciana (demo)", "quinados", 70, 26000, 0, 30),
    ("D-MAD", "Roble tostado (demo)", "amaderados", 70, 12000, 0, 15),
]


def main(db_path: str) -> None:
    random.seed(11)
    db = DatabaseManager(db_path=db_path, schema_path=os.path.join(os.path.dirname(db_path) or ".", "schema", "schema.sql"))
    R = RepoPro(db)
    cat = catalogo()
    atr = cat.claves_atributos

    if any(r["nombre"].endswith("(demo)") for r in R.recetas()):
        print("Los datos demo ya estaban cargados. Nada que hacer.")
        return

    R.sincronizar_tinturas()
    ings = []
    for iid, nombre, grupo, abv, costo, dmin, dmax in DEMO_INGREDIENTES:
        ing = Ingrediente(iid, nombre, "tintura", abv, 0, costo, grupo, None, dmin, dmax,
                          cat.impacto_grupo(grupo), cat.dosis_ref_ml_l)
        R.guardar_ingrediente(ing)
        ings.append(ing)
    ins = Insumos(alcohol_abv=96, costo_alcohol_l=9000, costo_azucar_kg=1500, costo_agua_l=50,
                  forma_azucar="jarabe", jarabe_brix=66.7, vino_abv=12, vino_azucar_g_l=4,
                  costo_vino_l=3000, costo_envase_unidad=2500, volumen_envase_ml=750)
    R.guardar_insumos(ins)
    for p in ["Ana (demo)", "Bruno (demo)", "Carla (demo)", "Diego (demo)", "Eli (demo)", "Fede (demo)"]:
        R.agregar_panelista(p)

    fam = cat.familia("fernet")
    rid = R.crear_receta("fernet", "Fernet Competición (demo)", "Receta de ejemplo para recorrer FernetOS 3")
    objetivo = {"volumen_l": 10.0, "abv_pct": 40.0, "azucar_g_l": 150.0, "vino_pct": None}
    versiones = []
    padre = None
    for k, (dosis, nota, estado) in enumerate([
        ({"D-AMA": 18, "D-ARO": 14, "D-ESP": 10, "D-CIT": 6, "D-COR": 3}, "Primera aproximación", "en_prueba"),
        ({"D-AMA": 24, "D-ARO": 18, "D-ESP": 9, "D-CIT": 5, "D-COR": 4, "D-RAI": 3},
         "Más amargor y mentolado tras la cata 1; se suma angélica", "candidata"),
    ]):
        o = Objetivo(10, 40, 150)
        r = resolver_formula(o, ings, dosis, ins)
        perfil = predecir(ings, dosis, Contexto(150, 40), atr)
        padre = R.guardar_version(rid, objetivo, dosis, ins, fam.perfil_objetivo, perfil, r.como_tabla(),
                                  r.costo_por_litro, notas=nota, estado=estado, padre_id=padre, autor="demo")
        versiones.append((padre, dosis, r))

    hoy = date.today()
    lotes = []
    for (vid, dosis, r), dias, abv_med, az_real, estado in [
        (versiones[0], 120, 39.85, 152, "liberado"),
        (versiones[1], 75, 40.05, 149, "embotellado"),
    ]:
        lid = R.crear_lote(vid, 10, (hoy - timedelta(days=dias)).isoformat(), r.como_tabla(), "Lote demo")
        R.actualizar_lote(lid, estado=estado)
        f0 = hoy - timedelta(days=dias)
        R.agregar_medicion(lid, "abv", abv_med, (f0 + timedelta(days=2)).isoformat(), "destilación + alcohómetro")
        R.agregar_medicion(lid, "densidad", round(fisica.densidad_producto(abv_med, az_real), 4), (f0 + timedelta(days=2)).isoformat(), "densímetro")
        R.agregar_medicion(lid, "ph", 4.6, (f0 + timedelta(days=2)).isoformat())
        R.agregar_medicion(lid, "turbidez", 2.1, (f0 + timedelta(days=30)).isoformat(), "turbidímetro")
        R.agregar_medicion(lid, "prueba_frio", 1, (f0 + timedelta(days=32)).isoformat(), "48 h a 2 °C")
        R.agregar_medicion(lid, "volumen", 9.8, (f0 + timedelta(days=35)).isoformat())
        R.registrar_evento(lid, "filtrado", "Cold crash 48 h a 2 °C + filtro 5 µm", (f0 + timedelta(days=33)).isoformat())
        lotes.append(lid)

    panel = [p["nombre"] for p in R.panelistas()]
    sesgo = {p: random.uniform(-0.6, 0.6) for p in panel}
    muestras = [{"codigo": "318", "lote_id": lotes[0], "etiqueta": "Lote v1"},
                {"codigo": "742", "lote_id": lotes[1], "etiqueta": "Lote v2"}]
    sid = R.crear_sesion("Perfil v1 vs v2 (demo)", "descriptiva", "fernet", muestras,
                         config={"atributos": [a for a in atr if fam.perfil_objetivo[a] >= 2.0]},
                         fecha=(hoy - timedelta(days=20)).isoformat())
    for p in panel[:5]:
        for mu, (_, dosis, _) in zip(muestras, versiones):
            real = predecir(ings, dosis, Contexto(150, 40), atr)
            real["amargor"] -= 0.8  # el panel percibe menos amargor que el modelo
            for rep in (1, 2):
                vals = {a: round(min(max(real[a] + sesgo[p] + random.gauss(0, 0.5), 0), 10), 1)
                        for a in atr if fam.perfil_objetivo[a] >= 2.0}
                R.agregar_respuesta(sid, p, mu["codigo"], atributos=vals, replica=rep)

    sid_t = R.crear_sesion("Triangular v1 vs v2 (demo)", "triangular", "fernet",
                           [{"codigo": "A", "lote_id": lotes[0], "etiqueta": "Lote v1"},
                            {"codigo": "B", "lote_id": lotes[1], "etiqueta": "Lote v2"}],
                           fecha=(hoy - timedelta(days=18)).isoformat())
    for k in range(12):
        R.agregar_respuesta(sid_t, f"Catador {k + 1}", None, eleccion="acierto" if k < 8 else "error")

    sid_r = R.crear_sesion("Simulacro de jurado lote v2 (demo)", "rubrica", "fernet",
                           [{"codigo": "742", "lote_id": lotes[1], "etiqueta": "Lote v2"}],
                           rubrica="fernetos_15_30_55", fecha=(hoy - timedelta(days=10)).isoformat())
    rub = cat.rubricas["fernetos_15_30_55"]
    for p in panel:
        vals = {"visual": round(random.uniform(8.3, 9.4), 1), "aroma": round(random.uniform(7.9, 9.0), 1),
                "sabor": round(random.uniform(7.8, 9.1), 1)}
        R.agregar_respuesta(sid_r, p, "742", rubrica=vals, puntaje_global=rub.puntaje(vals),
                            comentario="Buen mentolado, final largo" if random.random() > 0.5 else "")

    R.guardar_referencia("Perfil 'más mentolado' (demo)", "fernet",
                         {**fam.perfil_objetivo, "mentolado": 7.5, "amargor": 7.5, "dulzor": 3.0})

    R.guardar_postulacion({
        "concurso": "Concurso regional de amargos (demo)", "categoria": "Fernet puro", "familia": "fernet",
        "fecha_limite": (hoy + timedelta(days=45)).isoformat(), "lote_id": lotes[1], "version_id": versiones[1][0],
        "rubrica": "fernetos_15_30_55", "abv_declarado": 40.0,
        "checklist": {"Inscripción y pago confirmados": True, "Ficha técnica del producto completa": True},
    })
    print("✅ Datos demo cargados en", db_path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join("data", "fernetos.db"))
    main(ap.parse_args().db)
