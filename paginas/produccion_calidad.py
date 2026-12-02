"""FernetOS 3 · Producción y calidad."""

import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from pro.ui import aviso_vacio, configurar_pagina, nombre_lote, nombre_version, repo, tabla_chequeos

configurar_pagina("Producción y calidad", "🏭")

from pro import calidad, fisica  # noqa: E402
from pro.familias import catalogo  # noqa: E402
from pro.formulacion import Insumos, Objetivo, resolver_formula  # noqa: E402
from pro.reportes import generar_pdf  # noqa: E402
from pro.repositorio import ESTADOS_LOTE, TIPOS_MEDICION  # noqa: E402

R = repo()
CAT = catalogo()
ss = st.session_state

st.title("🏭 Producción y calidad")
st.caption("Lotes trazables · plan vs. real · laboratorio · control de calidad · correcciones · consistencia entre lotes")

LOTES = R.lotes()
VERSIONES = R.versiones()

tabs = st.tabs(["📦 Lotes", "⚖️ Elaboración", "🔬 Laboratorio y QC", "📉 Consistencia", "📄 Ficha de lote"])


def _version(vid):
    return next((v for v in VERSIONES if v["id"] == vid), None) or R.version(vid)


def _selector_lote(key):
    if not LOTES:
        aviso_vacio("Todavía no hay lotes. Creá uno en la pestaña 📦 Lotes.")
        return None
    por_id = {l["id"]: l for l in LOTES}
    if ss.get(key) not in por_id:
        ss[key] = ss.get("lote_activo") if ss.get("lote_activo") in por_id else LOTES[0]["id"]
    lid = st.selectbox("Lote", list(por_id), key=key, format_func=lambda i: nombre_lote(por_id[i]))
    ss["lote_activo"] = lid
    return por_id[lid]


# =====================================================================
# LOTES
# =====================================================================
with tabs[0]:
    if LOTES:
        hoy = date.today()
        filas = []
        for l in LOTES:
            fam = CAT.familia(l["familia"])
            v = _version(l["version_id"])
            chk = calidad.evaluar_lote(l, v, fam, R.mediciones(l["id"]))
            dias = (hoy - calidad._fecha(l["fecha_elaboracion"])).days
            filas.append({"Código": l["codigo"], "Producto": f"{l['receta']} v{l['numero']}", "Familia": fam.nombre,
                          "Volumen L": l["volumen_l"], "Elaborado": l["fecha_elaboracion"][:10], "Días": dias,
                          "Reposo": min(dias / max(fam.maduracion_min_dias, 1), 1.0), "Estado": l["estado"],
                          "QC": calidad.ICONO[calidad.resumen_estado(chk)], "Ubicación": l["ubicacion"]})
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch",
                     column_config={"Reposo": st.column_config.ProgressColumn("Reposo mínimo", min_value=0, max_value=1, format="percent")})
    else:
        aviso_vacio("No hay lotes todavía.")

    st.subheader("➕ Nuevo lote")
    if not VERSIONES:
        aviso_vacio("Primero guardá una versión de receta en 🧬 Formulador Pro.")
    else:
        with st.form("nuevo_lote"):
            c1, c2, c3 = st.columns([3, 1, 1])
            vsel = c1.selectbox("Versión de receta", [v for v in VERSIONES if v["estado"] != "descartada"], format_func=nombre_version)
            vol = c2.number_input("Volumen (L)", 0.1, 10000.0, 10.0, 0.5)
            fecha = c3.date_input("Fecha de elaboración", date.today())
            notas = st.text_input("Notas (proveedores, lote de alcohol, etc.)")
            if st.form_submit_button("Crear lote", type="primary"):
                o = vsel["objetivo"]
                ins = Insumos(**{k: v for k, v in vsel["insumos"].items() if k in Insumos.__dataclass_fields__})
                fam = CAT.familia(vsel["familia"])
                ings = R.ingredientes(vsel["familia"])
                res = resolver_formula(Objetivo(vol, o["abv_pct"], o["azucar_g_l"], o.get("vino_pct")), ings, vsel["dosis"], ins)
                for a in res.avisos:
                    st.warning(a)
                if res.factible:
                    lid = R.crear_lote(vsel["id"], vol, fecha.isoformat(), res.como_tabla(), notas)
                    ss["lote_activo"] = lid
                    for k_ in ("sel_lote_elab", "sel_lote_lab", "sel_lote_ficha"):
                        ss.pop(k_, None)
                    st.success("Lote creado. Seguí en ⚖️ Elaboración para registrar lo que realmente pesaste.")
                    st.rerun()

# =====================================================================
# ELABORACIÓN
# =====================================================================
with tabs[1]:
    lote = _selector_lote("sel_lote_elab")
    if lote:
        v = _version(lote["version_id"])
        fam = CAT.familia(lote["familia"])
        o = v["objetivo"]
        plan = [l for l in lote["plan"] if l["rol"] != "envase"]
        st.markdown(f"**Objetivo:** {o['abv_pct']:.1f} % ABV · {o['azucar_g_l']:.0f} g/L"
                    + (f" · vino {o['vino_pct']:.0f} %" if o.get("vino_pct") else "") + f" · {lote['volumen_l']:g} L")
        st.caption("Cargá lo que REALMENTE agregaste (ml, o g para el azúcar seco). El sistema recalcula ABV, azúcar y volumen esperados.")
        filas = []
        for l in plan:
            es_seca = l["rol"] == "azucar" and abs(l["masa_g"] - l["azucar_g"]) < 1e-6
            q_plan = calidad.cantidad_planificada(l)
            filas.append({"Componente": l["componente"], "Unidad": "g" if es_seca else "ml",
                          "Plan": round(q_plan, 1), "Plan (masa g)": round(l["masa_g"], 1),
                          "Real": float(lote["real"].get(l["componente"], round(q_plan, 1)))})
        ed = st.data_editor(pd.DataFrame(filas), hide_index=True, width="stretch", key=f"real_{lote['id']}",
                            disabled=["Componente", "Unidad", "Plan", "Plan (masa g)"],
                            column_config={"Real": st.column_config.NumberColumn(min_value=0.0, format="%.1f")})
        real = {f["Componente"]: float(f["Real"]) for _, f in ed.iterrows()}
        pred = calidad.resultado_elaboracion(plan, real)
        m = st.columns(4)
        m[0].metric("ABV esperado", f"{pred.abv_pct:.2f} %", f"{pred.abv_pct - o['abv_pct']:+.2f}")
        m[1].metric("Azúcar esperado", f"{pred.azucar_g_l:.0f} g/L", f"{pred.azucar_g_l - o['azucar_g_l']:+.0f}")
        m[2].metric("Volumen esperado", f"{pred.volumen_ml / 1000:.2f} L", f"{pred.volumen_ml / 1000 - lote['volumen_l']:+.2f}")
        m[3].metric("Densidad esperada", f"{pred.densidad:.4f}")
        tol = fam.tolerancias.get("abv", 0.3)
        if abs(pred.abv_pct - o["abv_pct"]) > tol:
            corr = calidad.calcular_correccion(pred.volumen_ml / 1000, pred.abv_pct, pred.azucar_g_l, o["abv_pct"], o["azucar_g_l"],
                                               v["insumos"].get("alcohol_abv", 96.0))
            st.warning(f"Con estas cantidades el ABV queda fuera de tolerancia. Corrección sugerida: "
                       f"alcohol {corr.alcohol_ml:,.0f} ml · agua {corr.agua_ml:,.0f} ml · azúcar {corr.azucar_g:,.0f} g.")
        b1, b2, b3 = st.columns(3)
        if b1.button("💾 Guardar cantidades reales", type="primary"):
            R.actualizar_lote(lote["id"], real=real)
            if lote["estado"] == "planificado":
                R.actualizar_lote(lote["id"], estado="elaborado")
            R.registrar_evento(lote["id"], "elaboración", f"Real cargado · ABV esperado {pred.abv_pct:.2f} %")
            st.success("Guardado")
            st.rerun()
        ing_por_nombre = {i.nombre: i for i in R.ingredientes()}
        consumos = {ing_por_nombre[c].tintura_id: q for c, q in real.items()
                    if c in ing_por_nombre and ing_por_nombre[c].tintura_id}
        if b2.button("📦 Descontar tinturas del stock", disabled=bool(lote["stock_descontado"]) or not consumos,
                     help="Resta lo usado de la tabla de tinturas (módulo Stock clásico)."):
            for msg in R.descontar_stock(lote["id"], consumos):
                st.write("•", msg)
        nuevo_estado = b3.selectbox("Estado", ESTADOS_LOTE, index=ESTADOS_LOTE.index(lote["estado"]), key=f"est_{lote['id']}")
        if nuevo_estado != lote["estado"]:
            R.actualizar_lote(lote["id"], estado=nuevo_estado)
            st.rerun()

        st.subheader("Trazabilidad")
        e1, e2 = st.columns([2, 3])
        with e1.form(f"ev_{lote['id']}"):
            tipo_ev = st.selectbox("Evento", ["maceración", "filtrado", "cold crash", "trasiego", "ajuste", "embotellado", "observación"])
            det = st.text_input("Detalle")
            f_ev = st.date_input("Fecha", date.today())
            ubic = st.text_input("Ubicación del lote", lote["ubicacion"])
            if st.form_submit_button("Registrar"):
                R.registrar_evento(lote["id"], tipo_ev, det, f_ev.isoformat())
                if ubic != lote["ubicacion"]:
                    R.actualizar_lote(lote["id"], ubicacion=ubic)
                st.rerun()
        e2.dataframe(pd.DataFrame(R.eventos(lote["id"]))[["fecha", "evento", "detalle"]], hide_index=True, width="stretch")

# =====================================================================
# LABORATORIO Y QC
# =====================================================================
with tabs[2]:
    lote = _selector_lote("sel_lote_lab")
    if lote:
        v = _version(lote["version_id"])
        fam = CAT.familia(lote["familia"])
        meds = R.mediciones(lote["id"])
        c1, c2 = st.columns([2, 3])
        with c1:
            st.markdown("#### Nueva medición")
            with st.form(f"med_{lote['id']}", clear_on_submit=True):
                tipo = st.selectbox("Tipo", list(TIPOS_MEDICION), format_func=lambda t: f"{t} ({TIPOS_MEDICION[t]})")
                valor = st.number_input("Valor", value=0.0, format="%.4f")
                f_m = st.date_input("Fecha", date.today())
                metodo = st.text_input("Método / instrumento", placeholder="ej. destilación + alcohómetro 30-40")
                if st.form_submit_button("Agregar", type="primary"):
                    R.agregar_medicion(lote["id"], tipo, valor, f_m.isoformat(), metodo)
                    st.rerun()
            st.caption("💡 ABV en licores dulces: destilá 100 ml, recuperá el destilado a 100 ml con agua y medí con alcohómetro a 20 °C. "
                       "Con ABV real + densidad, el sistema estima el azúcar.")
        with c2:
            st.markdown("#### Control de calidad")
            chk = calidad.evaluar_lote(lote, v, fam, meds)
            est = calidad.resumen_estado(chk)
            st.markdown(f"**Estado general:** {calidad.ICONO[est]} {est.upper()}")
            st.dataframe(tabla_chequeos(chk), hide_index=True, width="stretch")

        if meds:
            st.markdown("#### Registro")
            dfm = pd.DataFrame(meds)
            st.dataframe(dfm[["id", "fecha", "tipo", "valor", "unidad", "metodo"]], hide_index=True, width="stretch")
            borrar = st.selectbox("Eliminar medición", [None] + [m["id"] for m in meds],
                                  format_func=lambda i: "—" if i is None else f"#{i}")
            if borrar and st.button("🗑️ Eliminar"):
                R.eliminar_medicion(borrar)
                st.rerun()
            series = dfm[dfm["tipo"].isin(["abv", "densidad", "turbidez", "ph"])]
            if len(series) >= 2:
                st.plotly_chart(px.line(series, x="fecha", y="valor", facet_row="tipo", markers=True, height=420)
                                .update_yaxes(matches=None), width="stretch")

        st.markdown("#### 🛠️ Corrección del lote")
        ult = calidad.ultimas_mediciones(meds)
        o = v["objetivo"]
        abv_act = ult.get("abv", o["abv_pct"])
        az_act = (fisica.azucar_desde_densidad(ult["densidad"], ult["abv"]) if "densidad" in ult and "abv" in ult else o["azucar_g_l"])
        huella = f"{lote['id']}_{len(meds)}_{meds[-1]['id'] if meds else 0}"  # se refresca al cargar mediciones
        k = st.columns(5)
        vol_act = k[0].number_input("Volumen actual (L)", 0.1, 10000.0, float(ult.get("volumen", lote["volumen_l"])), key=f"cv_{huella}")
        abv_act = k[1].number_input("ABV actual %", 0.0, 96.0, float(round(abv_act, 2)), 0.05, key=f"ca_{huella}")
        az_act = k[2].number_input("Azúcar actual g/L", 0.0, 600.0, float(round(az_act, 0)), 1.0, key=f"cs_{huella}")
        abv_o = k[3].number_input("ABV objetivo %", 0.0, 96.0, float(o["abv_pct"]), 0.05, key=f"co_{huella}")
        az_o = k[4].number_input("Azúcar objetivo g/L", 0.0, 600.0, float(o["azucar_g_l"]), 1.0, key=f"cz_{huella}")
        corr = calidad.calcular_correccion(vol_act, abv_act, az_act, abv_o, az_o, v["insumos"].get("alcohol_abv", 96.0))
        if corr.alcohol_ml + corr.agua_ml + corr.azucar_g < 1:
            st.success("El lote está en objetivo: no hace falta corregir.")
        else:
            st.info(f"Agregar **{corr.alcohol_ml:,.0f} ml de alcohol** · **{corr.agua_ml:,.0f} ml de agua** · **{corr.azucar_g:,.0f} g de azúcar** "
                    f"→ {corr.volumen_final_l:.2f} L a {corr.abv_final:.2f} % y {corr.azucar_final_g_l:.0f} g/L. {corr.nota}")

# =====================================================================
# CONSISTENCIA
# =====================================================================
with tabs[3]:
    if not VERSIONES:
        aviso_vacio("Sin versiones todavía.")
    else:
        con_lotes = [v for v in VERSIONES if any(l["version_id"] == v["id"] for l in LOTES)]
        receta_ids = list(dict.fromkeys(v["receta_id"] for v in con_lotes))
        if not receta_ids:
            aviso_vacio("Hace falta al menos un lote con mediciones.")
        else:
            rsel = st.selectbox("Receta", receta_ids, format_func=lambda r: next(v["receta"] for v in con_lotes if v["receta_id"] == r))
            filas = []
            for l in [l for l in LOTES if l["receta_id"] == rsel]:
                u = calidad.ultimas_mediciones(R.mediciones(l["id"]))
                az_e = fisica.azucar_desde_densidad(u["densidad"], u["abv"]) if "densidad" in u and "abv" in u else None
                filas.append({"Lote": l["codigo"], "Versión": f"v{l['numero']}", "Fecha": l["fecha_elaboracion"][:10],
                              "ABV": u.get("abv"), "Azúcar est.": az_e, "Densidad": u.get("densidad"),
                              "pH": u.get("ph"), "Turbidez": u.get("turbidez")})
            df = pd.DataFrame(filas).sort_values("Fecha")
            st.dataframe(df, hide_index=True, width="stretch")
            if df["ABV"].notna().sum() >= 2:
                fam = CAT.familia(next(v["familia"] for v in con_lotes if v["receta_id"] == rsel))
                obj_abv = next(v["objetivo"]["abv_pct"] for v in con_lotes if v["receta_id"] == rsel)
                tol = fam.tolerancias.get("abv", 0.3)
                fig = go.Figure(go.Scatter(x=df["Lote"], y=df["ABV"], mode="lines+markers", name="ABV medido",
                                           line=dict(color="#7a2e12")))
                for y, d in [(obj_abv, "solid"), (obj_abv + tol, "dash"), (obj_abv - tol, "dash")]:
                    fig.add_hline(y=y, line_dash=d, line_color="#2f6f4f" if d == "solid" else "#c48a1a")
                fig.update_layout(title="Carta de control de ABV (objetivo ± tolerancia)", height=360)
                st.plotly_chart(fig, width="stretch")
                sd = df["ABV"].std()
                st.metric("Desvío estándar entre lotes (ABV)", f"{sd:.2f} puntos",
                          "consistente" if sd <= tol / 2 else "revisar proceso", delta_color="normal" if sd <= tol / 2 else "inverse")

# =====================================================================
# FICHA DE LOTE
# =====================================================================
with tabs[4]:
    lote = _selector_lote("sel_lote_ficha")
    if lote:
        v = _version(lote["version_id"])
        fam = CAT.familia(lote["familia"])
        meds = R.mediciones(lote["id"])
        chk = calidad.evaluar_lote(lote, v, fam, meds)
        plan = [l for l in lote["plan"] if l["rol"] != "envase"]
        secciones = [
            ("Identificación", [["Campo", "Valor"], ["Código de lote", lote["codigo"]], ["Producto", f"{lote['receta']} v{lote['numero']}"],
                                ["Familia", fam.nombre], ["Volumen", f"{lote['volumen_l']:g} L"],
                                ["Elaboración", lote["fecha_elaboracion"][:10]], ["Estado", lote["estado"]], ["Ubicación", lote["ubicacion"] or "—"]]),
            ("Plan vs. real", [["Componente", "Plan", "Real", "Unidad"]] +
             [[l["componente"], f"{calidad.cantidad_planificada(l):.1f}", f"{lote['real'].get(l['componente'], calidad.cantidad_planificada(l)):.1f}",
               "g" if l["rol"] == "azucar" and abs(l["masa_g"] - l["azucar_g"]) < 1e-6 else "ml"] for l in plan]),
            ("Control de calidad", [["", "Control", "Valor", "Esperado", "Detalle"]] +
             [[c.estado.upper(), c.nombre, c.valor, c.esperado, c.detalle] for c in chk]),
            ("Mediciones", [["Fecha", "Tipo", "Valor", "Unidad", "Método"]] +
             [[m["fecha"][:10], m["tipo"], f"{m['valor']:g}", m["unidad"], m["metodo"]] for m in meds]),
            ("Trazabilidad", [["Fecha", "Evento", "Detalle"]] + [[e["fecha"][:10], e["evento"], e["detalle"]] for e in R.eventos(lote["id"])]),
        ]
        st.download_button("⬇️ Descargar ficha de lote (PDF)", generar_pdf(f"Ficha de lote {lote['codigo']}", f"{lote['receta']} · {fam.nombre}", secciones),
                           f"lote_{lote['codigo']}.pdf", "application/pdf", type="primary")
        st.dataframe(tabla_chequeos(chk), hide_index=True, width="stretch")
