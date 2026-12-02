"""FernetOS 3 · Preparación para competencia."""

import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import streamlit as st

from pro.ui import aviso_vacio, configurar_pagina, nombre_lote, radar, repo, tabla_chequeos

configurar_pagina("Preparación para competencia", "🏁")

from pro import calidad, competencia, estadistica  # noqa: E402
from pro.familias import catalogo  # noqa: E402
from pro.formulacion import Insumos, Objetivo, resolver_formula  # noqa: E402
from pro.modelo_sensorial import Contexto, indice_ajuste, predecir  # noqa: E402
from pro.reportes import generar_pdf  # noqa: E402

R = repo()
CAT = catalogo()
ATR = CAT.claves_atributos
ss = st.session_state

st.title("🏁 Preparación para competencia")
st.caption("Del lote a la copa del jurado: checklist, puntaje estimado, micro-ajuste guiado por la cata y dossier")

LOTES = R.lotes()
POST = R.postulaciones()
LOTE_POR_ID = {l["id"]: l for l in LOTES}


def _datos_lote(lote_id):
    """Sesiones y respuestas vinculadas a un lote (o a su versión)."""
    lote = LOTE_POR_ID.get(lote_id)
    if not lote:
        return None, None, [], [], 0
    v = R.version(lote["version_id"])
    rubrica_pts, descriptivas, n_resp = [], [], 0
    for s in R.sesiones(lote["familia"]):
        codigos = [m["codigo"] for m in s["muestras"]
                   if m.get("lote_id") == lote_id or m.get("version_id") == lote["version_id"]]
        if not codigos:
            continue
        resp = [r for r in R.respuestas(s["id"]) if r["muestra_codigo"] in codigos]
        n_resp += len(resp)
        if s["tipo"] == "rubrica":
            rubrica_pts.append((s, [r["puntaje_global"] for r in resp]))
        elif s["tipo"] == "descriptiva" and any(r["atributos"] for r in resp):
            descriptivas.append((s, resp))
    return lote, v, rubrica_pts, descriptivas, n_resp


def _perfil_medido(descriptivas):
    filas = [r for _, resp in descriptivas for r in resp]
    df = estadistica.tabla_descriptiva(filas, ATR)
    return df.groupby("atributo")["valor"].mean().to_dict() if not df.empty else {}


tabs = st.tabs(["🗓️ Postulaciones", "✅ Checklist", "🏅 Puntaje estimado", "🔧 Micro-ajuste", "📄 Dossier"])

# =====================================================================
# POSTULACIONES
# =====================================================================
with tabs[0]:
    if POST:
        hoy = date.today()
        filas = []
        for p in POST:
            lim = calidad._fecha(p["fecha_limite"])
            lote, v, *_ , n_resp = _datos_lote(p["lote_id"])
            meds = R.mediciones(p["lote_id"]) if lote else []
            auto = competencia.checklist_automatico(p, lote, v, CAT.familia(p["familia"]), meds, n_respuestas_panel=n_resp)
            man = {k: bool(p["checklist"].get(k)) for k in competencia.ITEMS_MANUALES}
            filas.append({"Concurso": p["concurso"], "Categoría": p["categoria"], "Familia": CAT.familia(p["familia"]).nombre,
                          "Lote": lote["codigo"] if lote else "—", "Fecha límite": p["fecha_limite"],
                          "Días": (lim - hoy).days if lim else None, "Preparación": competencia.progreso(auto, man), "Estado": p["estado"]})
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch",
                     column_config={"Preparación": st.column_config.ProgressColumn(min_value=0, max_value=1, format="percent")})
    else:
        aviso_vacio("Sin postulaciones. Cargá el concurso al que vas a mandar tu producto.")

    st.subheader("➕ Nueva postulación / editar")
    editar = st.selectbox("Editar", [None] + POST, format_func=lambda p: "— nueva —" if p is None else p["concurso"])
    base = editar or {}
    with st.form("post"):
        c1, c2, c3 = st.columns(3)
        concurso = c1.text_input("Concurso", base.get("concurso", ""))
        categoria = c2.text_input("Categoría", base.get("categoria", ""), placeholder="ej. Fernet puro, Bitter con soda")
        fams = list(CAT.familias)
        familia = c3.selectbox("Familia", fams, index=fams.index(base["familia"]) if base.get("familia") in fams else 0,
                               format_func=lambda k: CAT.familias[k].nombre)
        c4, c5, c6, c7 = st.columns(4)
        lim = c4.date_input("Fecha límite de envío", calidad._fecha(base.get("fecha_limite")) or date.today() + timedelta(days=60))
        lotes_f = [l for l in LOTES if l["familia"] == familia] or LOTES
        lids = [l["id"] for l in lotes_f]
        lote_sel = c5.selectbox("Lote a enviar", [None] + lids, index=(lids.index(base["lote_id"]) + 1) if base.get("lote_id") in lids else 0,
                                format_func=lambda i: "— elegir después —" if i is None else nombre_lote(LOTE_POR_ID[i]))
        rubs = list(CAT.rubricas)
        rub = c6.selectbox("Rúbrica del concurso", rubs, index=rubs.index(base["rubrica"]) if base.get("rubrica") in rubs else 0,
                           format_func=lambda k: CAT.rubricas[k].nombre)
        abv_d = c7.number_input("ABV a declarar %", 0.0, 96.0, float(base.get("abv_declarado") or CAT.familia(familia).abv.default), 0.1)
        c8, c9 = st.columns([1, 3])
        estados = ["preparando", "enviada", "resultado"]
        estado = c8.selectbox("Estado", estados, index=estados.index(base.get("estado", "preparando")))
        resultado = c9.text_input("Resultado / devolución del jurado", base.get("resultado", ""))
        notas = st.text_area("Notas (requisitos del reglamento, contacto, dirección de envío...)", base.get("notas", ""))
        if st.form_submit_button("💾 Guardar", type="primary") and concurso:
            R.guardar_postulacion({"id": base.get("id"), "concurso": concurso, "categoria": categoria, "familia": familia,
                                   "fecha_limite": lim.isoformat(), "lote_id": lote_sel,
                                   "version_id": LOTE_POR_ID[lote_sel]["version_id"] if lote_sel else None,
                                   "rubrica": rub, "abv_declarado": abv_d, "estado": estado, "resultado": resultado,
                                   "notas": notas, "checklist": base.get("checklist", {})})
            st.rerun()
    if editar and st.button("🗑️ Eliminar postulación"):
        R.eliminar_postulacion(editar["id"])
        st.rerun()


def _selector_post(key):
    if not POST:
        aviso_vacio("Primero creá una postulación.")
        return None
    return st.selectbox("Postulación", POST, format_func=lambda p: f"{p['concurso']} · {p['categoria']} · {p['fecha_limite']}", key=key)


# =====================================================================
# CHECKLIST
# =====================================================================
with tabs[1]:
    p = _selector_post("sel_post_chk")
    if p:
        fam = CAT.familia(p["familia"])
        lote, v, rub_pts, descr, n_resp = _datos_lote(p["lote_id"])
        meds = R.mediciones(lote["id"]) if lote else []
        otros = []
        if lote:
            for l in LOTES:
                if l["version_id"] == lote["version_id"] and l["id"] != lote["id"]:
                    u = calidad.ultimas_mediciones(R.mediciones(l["id"]))
                    if "abv" in u:
                        otros.append(u["abv"])
        pts = [x for _, ps in rub_pts for x in ps]
        rs = None
        if pts:
            rubrica = CAT.rubricas[p["rubrica"] or "fernetos_15_30_55"]
            rs = estadistica.resumen_puntajes(pts, CAT.medallas, rubrica.escala_max)
        auto = competencia.checklist_automatico(p, lote, v, fam, meds, otros, rs, n_resp)
        st.markdown("#### Controles automáticos")
        st.dataframe(tabla_chequeos(auto), hide_index=True, width="stretch")
        st.markdown("#### Tareas")
        marcado = {}
        cols = st.columns(2)
        for k, item in enumerate(competencia.ITEMS_MANUALES):
            marcado[item] = cols[k % 2].checkbox(item, bool(p["checklist"].get(item)), key=f"chk_{p['id']}_{k}")
        if marcado != {k: bool(p["checklist"].get(k)) for k in competencia.ITEMS_MANUALES}:
            R.guardar_postulacion({**{k: v_ for k, v_ in p.items() if k != "checklist"}, "checklist": marcado})
            st.rerun()
        prog = competencia.progreso(auto, marcado)
        st.progress(prog, text=f"Preparación: {prog * 100:.0f} %")

# =====================================================================
# PUNTAJE ESTIMADO
# =====================================================================
with tabs[2]:
    p = _selector_post("sel_post_pts")
    if p:
        fam = CAT.familia(p["familia"])
        lote, v, rub_pts, descr, _ = _datos_lote(p["lote_id"])
        rubrica = CAT.rubricas[p["rubrica"] or "fernetos_15_30_55"]
        if not lote:
            aviso_vacio("Asigná un lote a la postulación.")
        else:
            pts = [x for _, ps in rub_pts for x in ps if x is not None]
            c1, c2 = st.columns([2, 3])
            with c1:
                st.markdown(f"#### Simulacros de jurado ({rubrica.nombre})")
                if pts:
                    nj = st.slider("Jurado del concurso (personas)", 3, 15, 5)
                    rs = estadistica.resumen_puntajes(pts, CAT.medallas, rubrica.escala_max, nj)
                    st.metric("Puntaje medio estimado", f"{rs['media']:.2f} / {rubrica.escala_max:g}",
                              help=f"IC95 {rs['ic95'][0]:.2f}–{rs['ic95'][1]:.2f} · n = {rs['n']}")
                    st.markdown(f"**Medalla esperada:** {rs['medalla_esperada'] or 'ninguna'}")
                    for med, prob in rs["prob_medalla"].items():
                        st.progress(prob, text=f"P({med}) ≈ {prob * 100:.0f} %")
                    st.caption("Supone un jurado que puntúa como tu panel. Si tu panel es indulgente, la estimación es optimista.")
                else:
                    aviso_vacio("Hacé una sesión 'Simulacro de jurado' en 👅 Laboratorio sensorial con este lote.")
            with c2:
                st.markdown("#### Perfil percibido vs. objetivo")
                pm = _perfil_medido(descr)
                if pm:
                    obj = {a: fam.perfil_objetivo[a] for a in pm}
                    st.metric("Ajuste al perfil de la familia", f"{indice_ajuste(pm, obj, fam.pesos_atributos):.0f} / 100")
                    st.plotly_chart(radar({"Percibido (panel)": pm, "Objetivo": obj}, list(pm)), width="stretch")
                else:
                    aviso_vacio("Sin sesiones descriptivas de este lote todavía.")

# =====================================================================
# MICRO-AJUSTE
# =====================================================================
with tabs[3]:
    st.markdown("Toma lo que **tu panel percibió** del lote, lo compara con el objetivo y propone **cambios chicos de dosis** "
                "para la próxima versión (corrigiendo la diferencia entre el modelo y la realidad).")
    lotes_con_desc = [l for l in LOTES if _datos_lote(l["id"])[3]]
    if not lotes_con_desc:
        aviso_vacio("Necesitás un lote con al menos una sesión descriptiva.")
    else:
        lote = st.selectbox("Lote catado", lotes_con_desc, format_func=nombre_lote)
        _, v, _, descr, _ = _datos_lote(lote["id"])
        fam = CAT.familia(lote["familia"])
        pm = _perfil_medido(descr)
        refs = R.referencias(lote["familia"])
        meta = st.selectbox("Objetivo", ["Objetivo de la familia"] + [r["nombre"] for r in refs])
        obj_full = fam.perfil_objetivo if meta == "Objetivo de la familia" else next(r["perfil"] for r in refs if r["nombre"] == meta)
        obj = {a: obj_full[a] for a in pm}
        c1, c2, c3 = st.columns(3)
        agr = c1.slider("Agresividad del ajuste", 0.0, 1.0, 0.5, 0.1, help="Más alto = cambios de dosis más grandes.")
        aj_az = c2.checkbox("Permitir ajustar azúcar")
        vol_test = c3.number_input("Volumen de la prueba (ml)", 50, 5000, 250, 50, help="Para preparar el micro-lote de validación.")
        ings = R.ingredientes(lote["familia"])
        por_id = {i.id: i for i in ings}
        usados = [por_id[k] for k in v["dosis"] if k in por_id]
        o = v["objetivo"]
        ctx = Contexto(o["azucar_g_l"], o["abv_pct"], o.get("vino_pct") or 0.0)
        if st.button("🔧 Calcular micro-ajuste", type="primary"):
            ss["micro"] = (lote["id"], meta, competencia.sugerir_microajuste(
                usados, v["dosis"], pm, obj, ctx, fam.pesos_atributos, agresividad=agr,
                ajustar_azucar=aj_az, rango_azucar=(fam.azucar_g_l.min, fam.azucar_g_l.max)))
        if ss.get("micro") and ss["micro"][0] == lote["id"]:
            ma = ss["micro"][2]
            k1, k2 = st.columns([1, 1])
            with k1:
                st.metric("Ajuste percibido hoy", f"{ma.ajuste_actual:.0f} / 100")
                st.metric("Ajuste esperado con el cambio", f"{ma.ajuste_esperado:.0f} / 100", f"{ma.ajuste_esperado - ma.ajuste_actual:+.0f}")
                tabla = pd.DataFrame([{"Ingrediente": por_id[k].nombre, "Actual ml/L": v["dosis"].get(k, 0.0),
                                       "Nuevo ml/L": ma.dosis_nuevas.get(k, 0.0), "Δ ml/L": ma.deltas.get(k, 0.0),
                                       f"Δ para {vol_test} ml (ml)": ma.deltas.get(k, 0.0) * vol_test / 1000}
                                      for k in v["dosis"] if k in por_id])
                st.dataframe(tabla.round(2), hide_index=True, width="stretch")
                if aj_az:
                    st.caption(f"Azúcar: {o['azucar_g_l']:.0f} → {ma.azucar_nueva:.0f} g/L")
                st.caption("Para micro-dosis: usá pipeta o jeringa de 1 ml. Prepará A (actual) y B (ajustada) y corré una triangular.")
            with k2:
                st.plotly_chart(radar({"Esperado con ajuste": ma.perfil_esperado, "Percibido hoy": pm, "Objetivo": obj}, list(pm)),
                                width="stretch")
            if st.button("🧬 Crear nueva versión con este ajuste"):
                nuevo = Objetivo(o["volumen_l"], o["abv_pct"], ma.azucar_nueva if aj_az else o["azucar_g_l"], o.get("vino_pct"))
                ins = Insumos(**{k: v_ for k, v_ in v["insumos"].items() if k in Insumos.__dataclass_fields__})
                dosis_n = {k: d for k, d in ma.dosis_nuevas.items() if d > 0}
                res = resolver_formula(nuevo, ings, dosis_n, ins)
                perfil = predecir(ings, dosis_n, Contexto(nuevo.azucar_g_l, nuevo.abv_pct, nuevo.vino_pct or 0.0), ATR)
                vid = R.guardar_version(v["receta_id"], {**o, "azucar_g_l": nuevo.azucar_g_l}, dosis_n, ins, obj_full, perfil,
                                        res.como_tabla(), res.costo_por_litro, padre_id=v["id"], estado="en_prueba",
                                        notas=f"Micro-ajuste desde lote {lote['codigo']} (ajuste {ma.ajuste_actual:.0f}→{ma.ajuste_esperado:.0f})")
                st.success(f"Versión {vid} creada como 'en_prueba'. Elaborá un micro-lote y validala con una triangular.")
                del ss["micro"]

# =====================================================================
# DOSSIER
# =====================================================================
with tabs[4]:
    p = _selector_post("sel_post_dos")
    if p:
        fam = CAT.familia(p["familia"])
        lote, v, rub_pts, descr, n_resp = _datos_lote(p["lote_id"])
        if not lote:
            aviso_vacio("Asigná un lote a la postulación.")
        else:
            meds = R.mediciones(lote["id"])
            u = calidad.ultimas_mediciones(meds)
            auto = competencia.checklist_automatico(p, lote, v, fam, meds, n_respuestas_panel=n_resp)
            pts = [x for _, ps in rub_pts for x in ps if x is not None]
            rubrica = CAT.rubricas[p["rubrica"] or "fernetos_15_30_55"]
            rs = estadistica.resumen_puntajes(pts, CAT.medallas, rubrica.escala_max) if pts else {"n": 0}
            pm = _perfil_medido(descr)
            secciones = [
                ("Postulación", [["Campo", "Valor"], ["Concurso", p["concurso"]], ["Categoría", p["categoria"]],
                                 ["Fecha límite", p["fecha_limite"]], ["Rúbrica", rubrica.nombre], ["ABV declarado", f"{p['abv_declarado']:.1f} %"]]),
                ("Producto y lote", [["Campo", "Valor"], ["Producto", f"{lote['receta']} v{lote['numero']}"], ["Familia", fam.nombre],
                                     ["Lote", lote["codigo"]], ["Elaboración", lote["fecha_elaboracion"][:10]],
                                     ["ABV medido", f"{u['abv']:.2f} %" if "abv" in u else "—"],
                                     ["Densidad", f"{u['densidad']:.4f}" if "densidad" in u else "—"]]),
                ("Checklist automático", [["Estado", "Control", "Valor", "Esperado"]] + [[c.estado.upper(), c.nombre, c.valor, c.esperado] for c in auto]),
                ("Tareas", [["Tarea", "Hecho"]] + [[k, "sí" if p["checklist"].get(k) else "no"] for k in competencia.ITEMS_MANUALES]),
                ("Puntaje estimado", (f"Media {rs['media']:.2f} / {rubrica.escala_max:g} (n = {rs['n']}, IC95 {rs['ic95'][0]:.2f}–{rs['ic95'][1]:.2f}). "
                                      f"Medalla esperada: {rs['medalla_esperada'] or 'ninguna'}.") if rs["n"] else "Sin simulacros de jurado."),
                ("Perfil percibido por el panel (0-10)", [["Atributo", "Percibido", "Objetivo"]] +
                 [[CAT.nombre_atributo(a), f"{x:.1f}", f"{fam.perfil_objetivo[a]:.1f}"] for a, x in pm.items()] if pm else "Sin datos descriptivos."),
                ("Notas", p["notas"] or "—"),
            ]
            st.download_button("⬇️ Descargar dossier de competencia (PDF)",
                               generar_pdf(f"Dossier · {p['concurso']}", f"{lote['receta']} · lote {lote['codigo']}", secciones),
                               f"dossier_{p['id']}.pdf", "application/pdf", type="primary")
            st.caption("Uso interno: resume el estado del producto antes de enviarlo. No reemplaza la ficha que pida el concurso.")
