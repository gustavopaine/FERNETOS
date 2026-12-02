"""FernetOS 3 · Formulador Pro."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import plotly.express as px
import streamlit as st

from pro import fisica
from pro.ui import aviso_vacio, configurar_pagina, nombre_version, radar, repo, selector_familia

configurar_pagina("Formulador Pro", "🧬")

from pro.estadistica import tabla_descriptiva  # noqa: E402
from pro.familias import catalogo  # noqa: E402
from pro.formulacion import (  # noqa: E402
    TIPOS_INGREDIENTE, Ingrediente, Insumos, Objetivo, margen, resolver_formula, validar_contra_familia,
)
from pro.modelo_sensorial import (  # noqa: E402
    Contexto, Observacion, brechas, calibrar, indice_ajuste, optimizar, predecir, sensibilidad,
)
from pro.reportes import generar_pdf  # noqa: E402
from pro.repositorio import ESTADOS_VERSION  # noqa: E402

R = repo()
CAT = catalogo()
ATR = CAT.claves_atributos
ss = st.session_state
ss.setdefault("fp_editor_v", 0)

st.title("🧬 Formulador Pro")
st.caption("Balance de masas con contracción alcohol-agua · perfil sensorial predicho · optimización · versionado")

c0, c1 = st.columns([2, 3])
with c0:
    familia_k = selector_familia()
FAM = CAT.familia(familia_k)
with c1:
    st.markdown(
        f"<span class='fo-chip'>ABV {FAM.abv.min:g}–{FAM.abv.max:g} %</span>"
        f"<span class='fo-chip'>Azúcar {FAM.azucar_g_l.min:g}–{FAM.azucar_g_l.max:g} g/L</span>"
        + (f"<span class='fo-chip'>Vino {FAM.vino_pct.min:g}–{FAM.vino_pct.max:g} %</span>" if FAM.vino_pct else "")
        + f"<span class='fo-chip'>Reposo ≥ {FAM.maduracion_min_dias} d</span>"
        f"<br><span class='fo-hint'>{FAM.color_objetivo} · servicio: {', '.join(FAM.modos_servicio)}</span>",
        unsafe_allow_html=True,
    )

INGS = R.ingredientes(familia_k)
POR_ID = {i.id: i for i in INGS}
INS = R.insumos()

# Claves de estado por familia (cambiar de familia no arrastra el ABV de otra)
K_VOL, K_ABV, K_AZ, K_VINO = "fp_vol", f"fp_abv_{familia_k}", f"fp_az_{familia_k}", f"fp_vino_{familia_k}"
K_DOSIS = f"fp_dosis_{familia_k}"
ss.setdefault(K_DOSIS, {})
# (las claves de widgets se borran al cambiar de página: se respaldan en "_keep_")
for _k, _d in [(K_VOL, 1.0), (K_ABV, FAM.abv.default), (K_AZ, FAM.azucar_g_l.default)] + (
    [(K_VINO, FAM.vino_pct.default)] if FAM.es_vinica else []
):
    ss.setdefault(_k, float(ss.get("_keep_" + _k, _d)))


def objetivo_actual() -> Objetivo:
    return Objetivo(ss[K_VOL], ss[K_ABV], ss[K_AZ], ss.get(K_VINO) if FAM.es_vinica else None)

tabs = st.tabs(["🧪 Formular", "🎯 Optimizar", "🗂️ Versiones", "🌿 Ingredientes", "💲 Insumos y costos",
                "🧮 Calculadoras", "🧠 Calibrar modelo"])


def _contexto(obj: Objetivo) -> Contexto:
    return Contexto(obj.azucar_g_l, obj.abv_pct, obj.vino_pct or 0.0)


# =====================================================================
# FORMULAR
# =====================================================================
with tabs[0]:
    versiones_fam = [v for v in R.versiones() if v["familia"] == familia_k]
    with st.expander("📂 Cargar una versión guardada como punto de partida", expanded=False):
        if versiones_fam:
            vsel = st.selectbox("Versión", versiones_fam, format_func=nombre_version, key="fp_cargar_sel")
            if st.button("Cargar", key="fp_cargar_btn"):
                ss[K_DOSIS] = dict(vsel["dosis"])
                o = vsel["objetivo"]
                ss[K_VOL], ss[K_ABV], ss[K_AZ] = float(o["volumen_l"]), float(o["abv_pct"]), float(o["azucar_g_l"])
                if o.get("vino_pct"):
                    ss[K_VINO] = float(o["vino_pct"])
                ss["fp_padre"] = vsel["id"]
                ss["fp_receta_padre"] = vsel["receta_id"]
                ss["fp_editor_v"] += 1
                st.rerun()
        else:
            st.caption("Todavía no hay versiones de esta familia.")

    st.subheader("1 · Objetivo del producto terminado")
    o1, o2, o3, o4, o5 = st.columns(5)
    vol = o1.number_input("Volumen final (L)", 0.1, 5000.0, step=0.5, key=K_VOL)
    abv = o2.number_input("ABV objetivo (%)", 0.0, 60.0, step=0.1, key=K_ABV)
    az = o3.number_input("Azúcar (g/L)", 0.0, 500.0, step=5.0, key=K_AZ)
    vino = None
    if FAM.es_vinica:
        vino = o4.number_input("Vino (% v/v)", 0.0, 95.0, step=1.0, key=K_VINO)
    contraccion = o5.toggle("Contracción real", True, help="Calcula con densidades reales: el alcohol y el agua no suman volúmenes.")
    obj = Objetivo(vol, abv, az, vino)
    for _k in (K_VOL, K_ABV, K_AZ, K_VINO):
        if _k in ss:
            ss["_keep_" + _k] = ss[_k]
    for a in validar_contra_familia(obj, FAM):
        st.warning(a, icon="⚠️")

    st.subheader("2 · Ingredientes y dosis (ml por litro de producto)")
    if not INGS:
        aviso_vacio("No hay ingredientes. Creá tinturas en el módulo clásico o cargalas en la pestaña 🌿 Ingredientes.")
    filas = []
    for i in INGS:
        d = float(ss[K_DOSIS].get(i.id, 0.0))
        filas.append({"id": i.id, "Usar": d > 0, "Ingrediente": i.nombre, "Tipo": i.tipo,
                      "Grupo": i.grupo or "", "Dosis ml/L": d, "Mín": i.dosis_min_ml_l, "Máx": i.dosis_max_ml_l,
                      "ABV %": i.abv_pct, "Stock ml": i.stock_ml})
    df_ed = st.data_editor(
        pd.DataFrame(filas), key=f"fp_editor_{ss['fp_editor_v']}", hide_index=True, width="stretch",
        column_order=["Usar", "Ingrediente", "Tipo", "Grupo", "Dosis ml/L", "Mín", "Máx", "ABV %", "Stock ml"],
        disabled=["Ingrediente", "Tipo", "Grupo", "Mín", "Máx", "ABV %", "Stock ml"],
        column_config={"Dosis ml/L": st.column_config.NumberColumn(min_value=0.0, max_value=500.0, step=0.1, format="%.2f"),
                       "Stock ml": st.column_config.NumberColumn(format="%.0f")},
    ) if filas else pd.DataFrame()
    dosis = {}
    if not df_ed.empty:
        for _, f in df_ed.iterrows():
            if f["Usar"] and f["Dosis ml/L"] > 0:
                dosis[f["id"]] = float(f["Dosis ml/L"])
                if not (POR_ID[f["id"]].dosis_min_ml_l <= f["Dosis ml/L"] <= POR_ID[f["id"]].dosis_max_ml_l):
                    st.caption(f"⚠️ {f['Ingrediente']}: dosis fuera del rango recomendado.")
    ss[K_DOSIS] = dosis

    res = resolver_formula(obj, INGS, dosis, INS, contraccion=contraccion)
    ctx = _contexto(obj)
    perfil = predecir(INGS, dosis, ctx, ATR)
    ajuste = indice_ajuste(perfil, FAM.perfil_objetivo, FAM.pesos_atributos)

    st.subheader("3 · Resultado")
    for a in res.avisos:
        (st.error if not res.factible else st.warning)(a, icon="🚫" if not res.factible else "⚠️")
    m = st.columns(6)
    m[0].metric("ABV final", f"{res.mezcla.abv_pct:.2f} %")
    m[1].metric("Azúcar", f"{res.mezcla.azucar_g_l:.0f} g/L")
    m[2].metric("Densidad esperada", f"{res.mezcla.densidad:.4f}")
    m[3].metric("Contracción", f"{res.contraccion_ml:,.0f} ml", help="Volumen que 'desaparece' al mezclar alcohol y agua.")
    m[4].metric("Costo / L", f"$ {res.costo_por_litro:,.0f}")
    m[5].metric("Ajuste al perfil", f"{ajuste:.0f} / 100")

    cf, cr = st.columns([3, 2])
    with cf:
        tabla = pd.DataFrame(res.como_tabla())
        tabla["%"] = tabla["volumen_ml"] / (vol * 1000) * 100
        st.dataframe(
            tabla[["componente", "rol", "volumen_ml", "masa_g", "abv_pct", "azucar_g", "%", "costo"]].rename(columns={
                "componente": "Componente", "rol": "Rol", "volumen_ml": "Volumen ml", "masa_g": "Masa g",
                "abv_pct": "ABV %", "azucar_g": "Azúcar g", "costo": "Costo $"}),
            hide_index=True, width="stretch",
            column_config={c: st.column_config.NumberColumn(format="%.1f") for c in ["Volumen ml", "Masa g", "Azúcar g", "%", "Costo $"]},
        )
        st.caption("💡 Pesá en balanza (columna Masa g): es más preciso que medir volúmenes, sobre todo el alcohol y el jarabe.")
        ap = fisica.abv_aparente(res.mezcla.densidad)
        st.caption(
            f"🔎 Un alcohómetro en el producto terminado leería ≈ {ap:.1f} % (obscuración por azúcar: "
            f"{res.mezcla.abv_pct - ap:.1f} puntos)." if ap is not None else
            "🔎 Con este azúcar la densidad supera a la del agua: el alcohómetro no sirve sin destilar la muestra.")
    with cr:
        st.plotly_chart(radar({"Predicho": perfil, "Objetivo familia": FAM.perfil_objetivo}), width="stretch")
        top = [b for b in brechas(perfil, FAM.perfil_objetivo) if abs(b[1]) >= 0.8][:4]
        if top:
            st.markdown("**Mayores brechas vs. objetivo:** " + " · ".join(
                f"{CAT.nombre_atributo(a)} {'↑' if d > 0 else '↓'}{abs(d):.1f}" for a, d in top))

    with st.expander("📈 Sensibilidad: qué mueve cada ingrediente (+1 ml/L)"):
        usados = [POR_ID[k] for k in dosis]
        if usados:
            sens = sensibilidad(usados, dosis, ctx, ATR)
            sdf = pd.DataFrame({POR_ID[k].nombre: v for k, v in sens.items()}).T
            sdf.columns = [CAT.nombre_atributo(c) for c in sdf.columns]
            st.plotly_chart(px.imshow(sdf.round(2), text_auto=True, color_continuous_scale="RdBu_r",
                                      color_continuous_midpoint=0, aspect="auto"), width="stretch")
        else:
            st.caption("Elegí ingredientes primero.")

    st.subheader("4 · Guardar como versión")
    recetas = R.recetas(familia_k)
    g1, g2 = st.columns(2)
    with g1:
        opciones = ["➕ Nueva receta"] + [r["id"] for r in recetas]
        idx = opciones.index(ss["fp_receta_padre"]) if ss.get("fp_receta_padre") in opciones else 0
        dest = st.selectbox("Receta", opciones, index=idx,
                            format_func=lambda x: x if x.startswith("➕") else next(r["nombre"] for r in recetas if r["id"] == x))
        nombre_nueva = st.text_input("Nombre de la receta nueva", f"{FAM.nombre} competición") if dest.startswith("➕") else None
    with g2:
        estado = st.selectbox("Estado", ESTADOS_VERSION)
        notas = st.text_area("Notas de la versión (qué cambiaste y por qué)", height=80)
    if st.button("💾 Guardar versión", type="primary", disabled=not res.factible):
        rid = R.crear_receta(familia_k, nombre_nueva) if dest.startswith("➕") else dest
        vid = R.guardar_version(
            rid, {"volumen_l": vol, "abv_pct": abv, "azucar_g_l": az, "vino_pct": vino}, dosis, INS,
            FAM.perfil_objetivo, perfil, res.como_tabla(), res.costo_por_litro, notas=notas, estado=estado,
            padre_id=ss.get("fp_padre") if ss.get("fp_receta_padre") == rid else None,
        )
        ss["fp_padre"], ss["fp_receta_padre"] = vid, rid
        st.success(f"Guardada {vid}")

# =====================================================================
# OPTIMIZAR
# =====================================================================
with tabs[1]:
    st.markdown("Busca las dosis que acercan el **perfil predicho** al objetivo, respetando dosis mín./máx. y stock.")
    if not INGS:
        aviso_vacio("No hay ingredientes para optimizar.")
    else:
        pool = st.multiselect("Ingredientes candidatos", [i.id for i in INGS],
                              default=list(ss[K_DOSIS]) or [i.id for i in INGS if i.tipo == "tintura"][:6],
                              format_func=lambda k: POR_ID[k].nombre)
        with st.expander("🎚️ Perfil objetivo (editable; por defecto, el de la familia)"):
            refs = R.referencias(familia_k)
            base_sel = st.selectbox("Partir de", ["Objetivo de la familia"] + [r["nombre"] for r in refs])
            base_perfil = FAM.perfil_objetivo if base_sel == "Objetivo de la familia" else next(r["perfil"] for r in refs if r["nombre"] == base_sel)
            cols = st.columns(4)
            objetivo_perfil = {a: cols[k % 4].slider(CAT.nombre_atributo(a), 0.0, 10.0, float(base_perfil.get(a, 0.0)), 0.5,
                                                     key=f"opt_obj_{a}_{base_sel}") for k, a in enumerate(ATR)}
        p1, p2, p3 = st.columns(3)
        peso_costo = p1.slider("Peso del costo", 0.0, 2.0, 0.0, 0.1, help="0 = solo perfil. Más alto = prefiere fórmulas baratas.")
        fijos = p2.multiselect("Fijar dosis de", pool, format_func=lambda k: POR_ID[k].nombre)
        opt_az = p3.checkbox("Optimizar también el azúcar", help=f"Dentro de {FAM.azucar_g_l.min:g}–{FAM.azucar_g_l.max:g} g/L")
        if st.button("🎯 Optimizar", type="primary", disabled=not pool):
            obj_o = objetivo_actual()
            with st.spinner("Explorando combinaciones..."):
                ro = optimizar([POR_ID[k] for k in pool], objetivo_perfil, _contexto(obj_o), FAM.pesos_atributos,
                               dosis_inicial=ss[K_DOSIS], volumen_l=obj_o.volumen_l, peso_costo=peso_costo,
                               fijos=set(fijos), optimizar_azucar=opt_az,
                               rango_azucar=(FAM.azucar_g_l.min, FAM.azucar_g_l.max))
            ss["fp_opt"] = (ro, objetivo_perfil)
        if "fp_opt" in ss:
            ro, objetivo_perfil = ss["fp_opt"]
            actual = predecir(INGS, ss[K_DOSIS], _contexto(objetivo_actual()), ATR)
            a1, a2 = st.columns([2, 3])
            with a1:
                st.metric("Ajuste al perfil", f"{ro.ajuste:.0f} / 100",
                          f"{ro.ajuste - indice_ajuste(actual, objetivo_perfil, FAM.pesos_atributos):+.0f} vs. actual")
                comp = pd.DataFrame([{"Ingrediente": POR_ID[k].nombre, "Actual ml/L": ss[K_DOSIS].get(k, 0.0),
                                      "Propuesto ml/L": v, "Δ": v - ss[K_DOSIS].get(k, 0.0)} for k, v in ro.dosis_ml_l.items()])
                st.dataframe(comp, hide_index=True, width="stretch",
                             column_config={c: st.column_config.NumberColumn(format="%.2f") for c in ["Actual ml/L", "Propuesto ml/L", "Δ"]})
                if opt_az:
                    st.caption(f"Azúcar propuesto: **{ro.azucar_g_l:.0f} g/L**")
                st.caption(f"Costo de tinturas: $ {ro.costo_tinturas_l:,.0f} por litro")
                if st.button("✅ Aplicar a la fórmula"):
                    ss[K_DOSIS] = {k: v for k, v in ro.dosis_ml_l.items() if v > 0}
                    if opt_az:
                        ss[K_AZ] = float(round(ro.azucar_g_l, 0))
                    ss["fp_editor_v"] += 1
                    del ss["fp_opt"]
                    st.rerun()
            with a2:
                st.plotly_chart(radar({"Propuesto": ro.perfil, "Actual": actual, "Objetivo": objetivo_perfil}), width="stretch")
            st.caption("El modelo orienta; la decisión la toma la cata. Probá la propuesta en micro-lote (100–250 ml) antes de escalar.")

# =====================================================================
# VERSIONES
# =====================================================================
with tabs[2]:
    recetas = R.recetas(familia_k)
    if not recetas:
        aviso_vacio("Guardá una versión desde 🧪 Formular para empezar el historial.")
    else:
        rsel = st.selectbox("Receta", recetas, format_func=lambda r: f"{r['nombre']} ({r['n_versiones']} versiones)")
        vers = R.versiones(rsel["id"])
        st.dataframe(pd.DataFrame([{
            "Versión": f"v{v['numero']}", "Estado": v["estado"], "Fecha": v["fecha"][:16].replace("T", " "),
            "ABV": v["objetivo"].get("abv_pct"), "Azúcar g/L": v["objetivo"].get("azucar_g_l"),
            "Ajuste": indice_ajuste(v["perfil_predicho"], v["perfil_objetivo"] or FAM.perfil_objetivo, FAM.pesos_atributos) if v["perfil_predicho"] else None,
            "Costo/L": v["costo_l"], "Deriva de": (v["padre_id"] or "").split("-")[-1], "Notas": v["notas"]} for v in vers]),
            hide_index=True, width="stretch",
            column_config={"Ajuste": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
                           "Costo/L": st.column_config.NumberColumn(format="$ %.0f")})

        e1, e2, e3 = st.columns(3)
        vcambio = e1.selectbox("Cambiar estado de", vers, format_func=lambda v: f"v{v['numero']}")
        nuevo = e2.selectbox("Nuevo estado", ESTADOS_VERSION, index=ESTADOS_VERSION.index(vcambio["estado"]))
        e3.write("")
        if e3.button("Actualizar estado"):
            R.cambiar_estado_version(vcambio["id"], nuevo)
            st.rerun()

        if len(vers) >= 2:
            st.subheader("Comparar versiones")
            d1, d2 = st.columns(2)
            va = d1.selectbox("Versión A", vers, index=1, format_func=lambda v: f"v{v['numero']}")
            vb = d2.selectbox("Versión B", vers, index=0, format_func=lambda v: f"v{v['numero']}")
            ids = sorted(set(va["dosis"]) | set(vb["dosis"]))
            diff = pd.DataFrame([{"Ingrediente": POR_ID[k].nombre if k in POR_ID else k,
                                  f"v{va['numero']} ml/L": va["dosis"].get(k, 0.0), f"v{vb['numero']} ml/L": vb["dosis"].get(k, 0.0),
                                  "Δ ml/L": vb["dosis"].get(k, 0.0) - va["dosis"].get(k, 0.0)} for k in ids])
            for campo, et in [("abv_pct", "ABV %"), ("azucar_g_l", "Azúcar g/L"), ("vino_pct", "Vino %")]:
                a_, b_ = va["objetivo"].get(campo), vb["objetivo"].get(campo)
                if a_ is not None or b_ is not None:
                    diff.loc[len(diff)] = [et, a_ or 0.0, b_ or 0.0, (b_ or 0.0) - (a_ or 0.0)]
            x1, x2 = st.columns([3, 2])
            x1.dataframe(diff.style.map(lambda v: "color:#2f6f4f" if isinstance(v, float) and v > 0 else ("color:#9b2c2c" if isinstance(v, float) and v < 0 else ""), subset=["Δ ml/L"]),
                         hide_index=True, width="stretch")
            x2.plotly_chart(radar({f"v{vb['numero']}": vb["perfil_predicho"], f"v{va['numero']}": va["perfil_predicho"],
                                   "Objetivo": FAM.perfil_objetivo}, alto=360), width="stretch")

        st.subheader("Ficha técnica PDF")
        vpdf = st.selectbox("Versión", vers, format_func=lambda v: f"v{v['numero']} · {v['estado']}", key="vpdf")
        o = vpdf["objetivo"]
        secciones = [
            ("Especificación", [["Parámetro", "Valor"], ["Familia", FAM.nombre], ["ABV objetivo", f"{o['abv_pct']:.1f} %"],
                                ["Azúcar", f"{o['azucar_g_l']:.0f} g/L"], ["Vino", f"{o['vino_pct']:.0f} %" if o.get("vino_pct") else "—"],
                                ["Densidad esperada", f"{fisica.densidad_producto(o['abv_pct'], o['azucar_g_l']):.4f} g/ml"],
                                ["Costo por litro", f"$ {vpdf['costo_l']:,.0f}"], ["Estado", vpdf["estado"]]]),
            (f"Fórmula para {o['volumen_l']:g} L", [["Componente", "Volumen ml", "Masa g", "ABV %", "Azúcar g"]] +
             [[l["componente"], f"{l['volumen_ml']:.1f}", f"{l['masa_g']:.1f}", f"{l['abv_pct']:.1f}", f"{l['azucar_g']:.1f}"]
              for l in vpdf["formula"] if l["rol"] != "envase"]),
            ("Dosis de ingredientes (ml/L)", [["Ingrediente", "ml/L"]] +
             [[POR_ID[k].nombre if k in POR_ID else k, f"{v:.2f}"] for k, v in vpdf["dosis"].items()]),
            ("Perfil sensorial predicho vs. objetivo (0-10)", [["Atributo", "Predicho", "Objetivo"]] +
             [[CAT.nombre_atributo(a), f"{vpdf['perfil_predicho'].get(a, 0):.1f}", f"{FAM.perfil_objetivo[a]:.1f}"] for a in ATR]),
            ("Notas", vpdf["notas"] or "—"),
        ]
        st.download_button("⬇️ Descargar ficha técnica", generar_pdf(f"{vpdf['receta']} · v{vpdf['numero']}", FAM.nombre, secciones),
                           f"ficha_{vpdf['id']}.pdf", "application/pdf")

# =====================================================================
# INGREDIENTES
# =====================================================================
with tabs[3]:
    a, b = st.columns([1, 3])
    if a.button("🔄 Importar tinturas nuevas"):
        n = R.sincronizar_tinturas()
        st.toast(f"{n} tinturas importadas")
        st.rerun()
    b.caption("Las tinturas del módulo clásico se importan con el aporte sensorial por defecto de su grupo funcional. "
              "El stock se lee en vivo de la tabla de tinturas.")

    todos = R.ingredientes(incluir_inactivos=False)
    if todos:
        df_i = pd.DataFrame([{"id": i.id, "Nombre": i.nombre, "Tipo": i.tipo, "Grupo": i.grupo, "ABV %": i.abv_pct,
                              "Azúcar g/L": i.azucar_g_l, "Costo $/L": i.costo_por_litro, "Mín ml/L": i.dosis_min_ml_l,
                              "Máx ml/L": i.dosis_max_ml_l, "Ref ml/L": i.dosis_ref_ml_l} for i in todos])
        ed = st.data_editor(df_i, hide_index=True, width="stretch", key="ing_editor",
                            column_order=[c for c in df_i.columns if c != "id"],
                            column_config={"Tipo": st.column_config.SelectboxColumn(options=TIPOS_INGREDIENTE),
                                           "Grupo": st.column_config.SelectboxColumn(options=list(CAT.impacto_por_grupo))})
        if st.button("💾 Guardar cambios de la tabla"):
            for _, f in ed.iterrows():
                i = next(x for x in todos if x.id == f["id"])
                i.nombre, i.tipo, i.grupo = f["Nombre"], f["Tipo"], f["Grupo"]
                i.abv_pct, i.azucar_g_l, i.costo_por_litro = float(f["ABV %"]), float(f["Azúcar g/L"]), float(f["Costo $/L"])
                i.dosis_min_ml_l, i.dosis_max_ml_l, i.dosis_ref_ml_l = float(f["Mín ml/L"]), float(f["Máx ml/L"]), float(f["Ref ml/L"])
                R.guardar_ingrediente(i)
            st.success("Ingredientes actualizados")
            st.rerun()

        st.subheader("Aporte sensorial de un ingrediente")
        isel = st.selectbox("Ingrediente", todos, format_func=lambda i: i.nombre, key="imp_sel")
        st.caption(f"Cuánto sube cada atributo (0-10) con {isel.dosis_ref_ml_l:g} ml/L de {isel.nombre}.")
        cols = st.columns(4)
        nuevo_imp = {}
        for k, at in enumerate(ATR):
            v = cols[k % 4].number_input(CAT.nombre_atributo(at), 0.0, 10.0, float(isel.impacto.get(at, 0.0)), 0.1, key=f"imp_{isel.id}_{at}")
            if v > 0:
                nuevo_imp[at] = v
        i1, i2, i3 = st.columns(3)
        if i1.button("💾 Guardar aporte"):
            isel.impacto = nuevo_imp
            R.guardar_ingrediente(isel)
            st.success("Guardado")
        if i2.button("↺ Restaurar prior del grupo"):
            isel.impacto = CAT.impacto_grupo(isel.grupo)
            R.guardar_ingrediente(isel)
            st.rerun()
        if i3.button("🗑️ Desactivar ingrediente"):
            R.desactivar_ingrediente(isel.id)
            st.rerun()

    with st.expander("➕ Agregar ingrediente (vino, jarabe comprado, colorante, destilado, tintura externa...)"):
        with st.form("nuevo_ing"):
            n1, n2, n3 = st.columns(3)
            nombre = n1.text_input("Nombre")
            tipo = n2.selectbox("Tipo", TIPOS_INGREDIENTE)
            grupo = n3.selectbox("Grupo funcional", list(CAT.impacto_por_grupo), index=list(CAT.impacto_por_grupo).index("experimental"))
            n4, n5, n6, n7 = st.columns(4)
            abv_i = n4.number_input("ABV %", 0.0, 96.0, 70.0 if tipo == "tintura" else 0.0)
            az_i = n5.number_input("Azúcar g/L", 0.0, 1400.0, 0.0)
            costo_i = n6.number_input("Costo $/L", 0.0, value=0.0)
            dmax = n7.number_input("Dosis máx. ml/L", 0.0, 1000.0, 60.0)
            if st.form_submit_button("Agregar") and nombre:
                R.guardar_ingrediente(Ingrediente(id=f"I-{nombre[:12].upper().replace(' ', '_')}-{len(todos) + 1}", nombre=nombre,
                                                  tipo=tipo, grupo=grupo, abv_pct=abv_i, azucar_g_l=az_i, costo_por_litro=costo_i,
                                                  dosis_max_ml_l=dmax, impacto=CAT.impacto_grupo(grupo), dosis_ref_ml_l=CAT.dosis_ref_ml_l))
                st.rerun()

# =====================================================================
# INSUMOS Y COSTOS
# =====================================================================
with tabs[4]:
    with st.form("insumos"):
        st.markdown("**Alcohol, azúcar y agua**")
        c = st.columns(4)
        ins = Insumos(**INS.__dict__)
        ins.alcohol_abv = c[0].number_input("Graduación alcohol base %", 50.0, 96.5, INS.alcohol_abv, 0.1)
        ins.costo_alcohol_l = c[1].number_input("Costo alcohol $/L", 0.0, value=INS.costo_alcohol_l)
        ins.costo_azucar_kg = c[2].number_input("Costo azúcar $/kg", 0.0, value=INS.costo_azucar_kg)
        ins.costo_agua_l = c[3].number_input("Costo agua $/L", 0.0, value=INS.costo_agua_l)
        c = st.columns(4)
        ins.forma_azucar = c[0].selectbox("Forma del azúcar", ["seca", "jarabe"], index=["seca", "jarabe"].index(INS.forma_azucar))
        ins.jarabe_brix = c[1].number_input("°Brix del jarabe", 20.0, 80.0, INS.jarabe_brix, 0.1, help="2:1 en peso = 66,7 °Bx · 1:1 = 50 °Bx")
        st.markdown("**Vino base (familias vínicas)**")
        c = st.columns(4)
        ins.vino_abv = c[0].number_input("ABV del vino %", 5.0, 18.0, INS.vino_abv, 0.1)
        ins.vino_azucar_g_l = c[1].number_input("Azúcar residual del vino g/L", 0.0, 200.0, INS.vino_azucar_g_l)
        ins.costo_vino_l = c[2].number_input("Costo vino $/L", 0.0, value=INS.costo_vino_l)
        st.markdown("**Envase**")
        c = st.columns(4)
        ins.volumen_envase_ml = c[0].number_input("Volumen envase ml", 50.0, 3000.0, INS.volumen_envase_ml, 50.0)
        ins.costo_envase_unidad = c[1].number_input("Botella + tapa + etiqueta $", 0.0, value=INS.costo_envase_unidad)
        if st.form_submit_button("💾 Guardar insumos", type="primary"):
            R.guardar_insumos(ins)
            st.success("Insumos guardados")
            st.rerun()

    st.subheader("Calculadora de margen")
    k1, k2, k3 = st.columns(3)
    _o = objetivo_actual()
    _o.volumen_l = 1.0
    costo_l = k1.number_input("Costo por litro de líquido $", 0.0, value=float(resolver_formula(
        _o, INGS, ss[K_DOSIS], Insumos(**{**INS.__dict__, "costo_envase_unidad": 0})).costo_por_litro),
        help="Calculado con la fórmula actual; podés sobrescribirlo.")
    precio = k2.number_input("Precio de venta por botella $", 0.0, value=0.0)
    mg = margen(costo_l, precio, INS.volumen_envase_ml, INS.costo_envase_unidad)
    k3.metric("Costo por botella", f"$ {mg['costo_botella']:,.0f}")
    if precio:
        st.metric("Margen por botella", f"$ {mg['margen_botella']:,.0f}", f"{mg['margen_pct']:.0f} %")

# =====================================================================
# CALCULADORAS
# =====================================================================
with tabs[5]:
    q1, q2 = st.columns(2)
    with q1:
        st.markdown("#### 💧 Dilución con contracción")
        v0 = st.number_input("Volumen inicial (ml)", 1.0, 1e6, 1000.0, key="dil_v")
        a0 = st.number_input("ABV inicial %", 1.0, 96.5, 96.0, key="dil_a0")
        a1_ = st.number_input("ABV final %", 0.5, 96.0, 40.0, key="dil_a1")
        if a1_ < a0:
            agua = fisica.dilucion(v0, a0, a1_)
            ingenuo = v0 * a0 / a1_ - v0
            st.success(f"Agregar **{agua:,.0f} ml** de agua (regla de tres diría {ingenuo:,.0f} ml).")
        st.markdown("#### 🍬 Jarabe")
        pa = st.number_input("Partes de azúcar (peso)", 0.1, 10.0, 2.0, key="jp_a")
        pw = st.number_input("Partes de agua (peso)", 0.1, 10.0, 1.0, key="jp_w")
        bx = fisica.brix_por_proporcion(pa, pw)
        st.info(f"{bx:.1f} °Bx · densidad {fisica.densidad_relativa_por_brix(bx):.4f} · "
                f"{fisica.azucar_g_por_ml_jarabe(bx) * 1000:.0f} g de azúcar por litro de jarabe")
    with q2:
        st.markdown("#### 🔬 Laboratorio: densidad → azúcar / ABV")
        dens = st.number_input("Densidad medida a 20 °C (g/ml)", 0.80, 1.40, 1.0000, 0.0001, format="%.4f", key="lab_d")
        modo = st.radio("Conozco...", ["el ABV real (destilado)", "el azúcar"], horizontal=True)
        if modo.startswith("el ABV"):
            abv_r = st.number_input("ABV real %", 0.0, 60.0, 40.0, key="lab_abv")
            st.success(f"Azúcar estimado: **{fisica.azucar_desde_densidad(dens, abv_r):.0f} g/L**")
        else:
            az_r = st.number_input("Azúcar g/L", 0.0, 500.0, 150.0, key="lab_az")
            r_ = fisica.abv_desde_densidad(dens, az_r)
            st.success(f"ABV estimado: **{r_:.2f} %**" if r_ is not None else "Combinación imposible: revisá los datos.")
        st.markdown("#### 🧭 Lectura de alcohómetro en licor dulce")
        abv_t = st.number_input("ABV real %", 0.0, 60.0, 30.0, key="obs_a")
        az_t = st.number_input("Azúcar g/L", 0.0, 400.0, 100.0, key="obs_s")
        ap = fisica.abv_aparente(fisica.densidad_producto(abv_t, az_t))
        st.info(f"El alcohómetro leería **{ap:.1f} %** → corrección +{abv_t - ap:.1f} puntos." if ap is not None
                else "El alcohómetro no sirve: hay que destilar la muestra y medir el destilado.")

# =====================================================================
# CALIBRAR MODELO
# =====================================================================
with tabs[6]:
    st.markdown("Ajusta el **aporte sensorial de cada ingrediente** a lo que tu panel realmente percibió. "
                "Usa las sesiones descriptivas cuyas muestras están vinculadas a una versión o lote.")
    observaciones, origen = [], []
    lotes = {l["id"]: l for l in R.lotes()}
    for s in R.sesiones(familia_k):
        if s["tipo"] != "descriptiva":
            continue
        df_s = tabla_descriptiva(R.respuestas(s["id"]), ATR)
        if df_s.empty:
            continue
        medias = df_s.groupby(["muestra", "atributo"])["valor"].mean()
        for mu in s["muestras"]:
            vid = mu.get("version_id") or (lotes.get(mu.get("lote_id")) or {}).get("version_id")
            v = R.version(vid) if vid else None
            if not v or mu["codigo"] not in medias.index.get_level_values(0):
                continue
            perfil_m = medias.loc[mu["codigo"]].to_dict()
            o = v["objetivo"]
            observaciones.append(Observacion(v["dosis"], Contexto(o["azucar_g_l"], o["abv_pct"], o.get("vino_pct") or 0), perfil_m))
            origen.append(f"{s['nombre']} · {mu['codigo']} → {v['receta']} v{v['numero']}")
    st.write(f"Observaciones disponibles: **{len(observaciones)}**")
    if origen:
        st.caption(" · ".join(origen))
    usados_ids = sorted({k for o in observaciones for k in o.dosis_ml_l if k in POR_ID})
    if len(observaciones) < 2:
        aviso_vacio("Hacen falta al menos 2 muestras catadas (idealmente 5+ con dosis distintas) para calibrar.")
    else:
        fuerza = st.slider("Confianza en los priores", 0.05, 5.0, 1.0, 0.05,
                           help="Alto con pocos datos (cambios suaves). Bajo cuando tenés muchas catas.")
        if st.button("🧠 Calibrar"):
            ss["calib"] = calibrar([POR_ID[k] for k in usados_ids], observaciones, ATR, fuerza)
        if "calib" in ss:
            rc = ss["calib"]
            c1_, c2_ = st.columns(2)
            c1_.metric("Error medio antes", f"{rc.error_medio_antes:.2f} pts")
            c2_.metric("Error medio después", f"{rc.error_medio_despues:.2f} pts", f"{rc.error_medio_despues - rc.error_medio_antes:+.2f}", delta_color="inverse")
            filas_c = []
            for k, imp in rc.impactos.items():
                for at in ATR:
                    antes_v = POR_ID[k].impacto.get(at, 0.0)
                    if imp.get(at, 0.0) or antes_v:
                        filas_c.append({"Ingrediente": POR_ID[k].nombre, "Atributo": CAT.nombre_atributo(at),
                                        "Antes": antes_v, "Calibrado": imp.get(at, 0.0)})
            st.dataframe(pd.DataFrame(filas_c), hide_index=True, width="stretch")
            if st.button("✅ Aplicar calibración a los ingredientes"):
                for k, imp in rc.impactos.items():
                    i = POR_ID[k]
                    i.impacto = {a_: v_ for a_, v_ in imp.items() if v_ > 0}
                    R.guardar_ingrediente(i)
                del ss["calib"]
                st.success("Modelo actualizado")
                st.rerun()
