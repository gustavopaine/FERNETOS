"""FernetOS 3 · Laboratorio sensorial."""

import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import plotly.express as px
import streamlit as st

from pro.ui import aviso_vacio, codigo_ciego, configurar_pagina, nombre_lote, nombre_version, orden_servicio, radar, repo, selector_familia

configurar_pagina("Laboratorio sensorial", "👅")

from pro import estadistica  # noqa: E402
from pro.familias import catalogo  # noqa: E402
from pro.modelo_sensorial import indice_ajuste  # noqa: E402
from pro.repositorio import TIPOS_SESION  # noqa: E402

R = repo()
CAT = catalogo()
ATR = CAT.claves_atributos
ss = st.session_state

st.title("👅 Laboratorio sensorial")
st.caption("Catas a ciegas con estadística: perfiles descriptivos, pruebas de diferencia, preferencia y simulacros de jurado")

familia_k = selector_familia()
FAM = CAT.familia(familia_k)
LOTES = [l for l in R.lotes() if l["familia"] == familia_k]
VERS = [v for v in R.versiones() if v["familia"] == familia_k]
REFS = R.referencias(familia_k)

tabs = st.tabs(["🆕 Nueva sesión", "📝 Cargar respuestas", "📊 Resultados", "👥 Panel", "📌 Referencias"])


def _etiqueta_origen(m):
    return m.get("etiqueta") or m.get("lote_id") or m.get("version_id") or m.get("referencia_id") or "libre"


# =====================================================================
# NUEVA SESIÓN
# =====================================================================
with tabs[0]:
    tipo = st.selectbox("Tipo de sesión", list(TIPOS_SESION), format_func=lambda t: TIPOS_SESION[t])
    ayuda = {
        "descriptiva": "Cada catador puntúa cada atributo de 0 a 10. Ideal con réplicas para medir repetibilidad.",
        "triangular": "Se sirven 3 copas (2 iguales). ¿Notan la diferencia entre A y B? Útil para validar un cambio de proveedor o de proceso.",
        "duo_trio": "Se da una referencia y 2 copas; hay que identificar la igual a la referencia.",
        "preferencia": "¿Cuál prefieren, A o B? Usar con consumidores o bartenders, no con el panel entrenado.",
        "rubrica": "Tu panel puntúa como lo haría el jurado del concurso, con su rúbrica.",
    }
    st.caption(ayuda[tipo])
    c1, c2, c3 = st.columns(3)
    nombre = c1.text_input("Nombre de la sesión", f"{TIPOS_SESION[tipo].split(' (')[0]} {date.today():%d/%m}")
    modo = c2.selectbox("Modo de servicio", FAM.modos_servicio)
    fecha = c3.date_input("Fecha", date.today())

    n_fijo = 2 if tipo in ("triangular", "duo_trio", "preferencia") else None
    n = n_fijo or st.number_input("Cantidad de muestras", 1, 12, 2)
    opciones = ([("lote", l["id"], f"Lote · {nombre_lote(l)}") for l in LOTES]
                + [("version", v["id"], f"Versión · {nombre_version(v)}") for v in VERS]
                + [("referencia", r["id"], f"Referencia · {r['nombre']}") for r in REFS]
                + [("libre", None, "Otra muestra (comercial, prototipo...)")])
    muestras, codigos = [], []
    for k in range(int(n)):
        a, b, c = st.columns([3, 2, 1])
        op = a.selectbox(f"Muestra {'AB'[k] if n_fijo else k + 1}", opciones, format_func=lambda o: o[2], key=f"ns_op_{k}",
                         index=min(k, len(opciones) - 1))
        etiqueta = b.text_input("Etiqueta interna", op[2].split(" · ")[1] if " · " in op[2] else "", key=f"ns_et_{k}")
        cod = "AB"[k] if n_fijo else c.text_input("Código ciego", ss.setdefault(f"ns_cod_{k}", codigo_ciego(codigos)), key=f"ns_cod_in_{k}")
        codigos.append(cod)
        mu = {"codigo": cod, "etiqueta": etiqueta}
        if op[0] == "lote":
            mu["lote_id"] = op[1]
        elif op[0] == "version":
            mu["version_id"] = op[1]
        elif op[0] == "referencia":
            mu["referencia_id"] = op[1]
        muestras.append(mu)

    config, rubrica = {}, None
    if tipo == "descriptiva":
        config["atributos"] = st.multiselect("Atributos a evaluar", ATR, default=[a for a in ATR if FAM.perfil_objetivo[a] >= 2.0],
                                             format_func=CAT.nombre_atributo)
    if tipo == "rubrica":
        rubrica = st.selectbox("Rúbrica", list(CAT.rubricas), format_func=lambda k: CAT.rubricas[k].nombre)
    if len(set(codigos)) != len(codigos):
        st.error("Los códigos ciegos deben ser distintos.")
    elif st.button("Crear sesión", type="primary"):
        sid = R.crear_sesion(nombre, tipo, familia_k, muestras, modo, rubrica, config, fecha.isoformat())
        ss["sesion_activa"] = sid
        for k_ in ("sel_ses_carga", "sel_ses_res"):
            ss.pop(k_, None)
        for k in range(12):
            ss.pop(f"ns_cod_{k}", None)
        st.success("Sesión creada. Pasá a 📝 Cargar respuestas.")

# =====================================================================
# CARGAR RESPUESTAS
# =====================================================================
SESIONES = R.sesiones(familia_k)


def _selector_sesion(key, solo_abiertas=False):
    lista = [s for s in SESIONES if not solo_abiertas or s["estado"] == "abierta"]
    if not lista:
        aviso_vacio("No hay sesiones" + (" abiertas" if solo_abiertas else "") + " para esta familia.")
        return None
    por_id = {s["id"]: s for s in lista}
    if ss.get(key) not in por_id:
        ss[key] = ss.get("sesion_activa") if ss.get("sesion_activa") in por_id else lista[0]["id"]
    sid = st.selectbox("Sesión", list(por_id), key=key, format_func=lambda i: (
        f"{por_id[i]['fecha'][:10]} · {por_id[i]['nombre']} · {TIPOS_SESION[por_id[i]['tipo']].split(' (')[0]} "
        f"({por_id[i]['n_respuestas']} resp.)"))
    ss["sesion_activa"] = sid
    return por_id[sid]


with tabs[1]:
    s = _selector_sesion("sel_ses_carga", solo_abiertas=True)
    if s:
        panel = [p["nombre"] for p in R.panelistas()]
        with st.expander("🗒️ Hoja de servicio (orden balanceado por catador)"):
            if s["tipo"] in ("descriptiva", "rubrica") and panel:
                st.dataframe(orden_servicio([m["codigo"] for m in s["muestras"]], panel, semilla=sum(map(ord, s["id"]))),
                             hide_index=True, width="stretch")
                st.caption("Rotar el orden neutraliza el sesgo de 'la primera copa'. Agua y galleta neutra entre muestras; 1–2 min de pausa.")
            elif s["tipo"] in ("triangular", "duo_trio"):
                st.markdown("Combinaciones a rotar entre catadores: " + (
                    "AAB · ABA · BAA · BBA · BAB · ABB" if s["tipo"] == "triangular" else "Ref A: AB / BA · Ref B: AB / BA"))
            else:
                st.caption("Alternar el orden A-B / B-A entre catadores.")

        c1, c2 = st.columns([2, 1])
        pan = c1.selectbox("Catador", panel + ["➕ otro..."]) if panel else "➕ otro..."
        if pan == "➕ otro...":
            pan = c1.text_input("Nombre del catador")
        rep = c2.number_input("Réplica", 1, 5, 1) if s["tipo"] == "descriptiva" else 1

        with st.form(f"resp_{s['id']}", clear_on_submit=True):
            payload = []
            if s["tipo"] == "descriptiva":
                atrs = s["config"].get("atributos") or ATR
                for m in s["muestras"]:
                    st.markdown(f"**Muestra {m['codigo']}**")
                    cols = st.columns(4)
                    vals = {a: cols[k % 4].slider(CAT.nombre_atributo(a), 0.0, 10.0, 5.0, 0.5, key=f"d_{m['codigo']}_{a}") for k, a in enumerate(atrs)}
                    com = st.text_input("Comentario", key=f"dc_{m['codigo']}")
                    payload.append(dict(muestra_codigo=m["codigo"], atributos=vals, comentario=com))
            elif s["tipo"] == "rubrica":
                rub = CAT.rubricas[s["rubrica"]]
                for m in s["muestras"]:
                    st.markdown(f"**Muestra {m['codigo']}**")
                    cols = st.columns(len(rub.criterios))
                    vals = {k: cols[i].number_input(f"{c['nombre']} (×{c['peso']:.0%})", 0.0, rub.escala_max, rub.escala_max * 0.8,
                                                    rub.escala_max / 20, key=f"r_{m['codigo']}_{k}") for i, (k, c) in enumerate(rub.criterios.items())}
                    com = st.text_input("Comentario de jurado", key=f"rc_{m['codigo']}")
                    payload.append(dict(muestra_codigo=m["codigo"], rubrica=vals, puntaje_global=rub.puntaje(vals), comentario=com))
            elif s["tipo"] in ("triangular", "duo_trio"):
                ac = st.radio("¿Identificó correctamente la muestra distinta / igual?", ["acierto", "error"], horizontal=True)
                com = st.text_input("¿Qué diferencia describió?")
                payload.append(dict(eleccion=ac, comentario=com))
            else:
                el = st.radio("Prefiere", [m["codigo"] for m in s["muestras"]], horizontal=True)
                com = st.text_input("¿Por qué?")
                payload.append(dict(muestra_codigo=el, eleccion=el, comentario=com))
            if st.form_submit_button("💾 Guardar respuesta", type="primary"):
                if not pan:
                    st.error("Falta el nombre del catador.")
                else:
                    for p in payload:
                        R.agregar_respuesta(s["id"], pan, replica=int(rep), **p)
                    st.success(f"Guardado: {pan}")
                    st.rerun()

        resp = R.respuestas(s["id"])
        if resp:
            st.caption(f"{len(resp)} respuestas cargadas · catadores: {', '.join(sorted({r['panelista'] for r in resp}))}")
        cc1, cc2 = st.columns(2)
        if cc1.button("🔒 Cerrar sesión"):
            R.cerrar_sesion(s["id"])
            st.rerun()

# =====================================================================
# RESULTADOS
# =====================================================================
with tabs[2]:
    s = _selector_sesion("sel_ses_res")
    if s:
        resp = R.respuestas(s["id"])
        etiquetas = {m["codigo"]: _etiqueta_origen(m) for m in s["muestras"]}
        revelar = st.toggle("Revelar identidad de las muestras", value=s["estado"] != "abierta")
        nom = (lambda c: f"{c} · {etiquetas.get(c, '')}") if revelar else (lambda c: c)
        if not resp:
            aviso_vacio("La sesión todavía no tiene respuestas.")
        elif s["tipo"] == "descriptiva":
            atrs = s["config"].get("atributos") or ATR
            df = estadistica.tabla_descriptiva(resp, atrs)
            medias = estadistica.medias_por_muestra(df)
            perfiles = {nom(c): medias.loc[c].to_dict() for c in medias.index}
            obj = {a: FAM.perfil_objetivo[a] for a in atrs}
            extra = {f"Ref · {r['nombre']}": r["perfil"] for r in REFS[:2]}
            c1, c2 = st.columns([3, 2])
            c1.plotly_chart(radar({**perfiles, "Objetivo familia": obj, **extra}, atrs), width="stretch")
            with c2:
                aj = pd.DataFrame([{"Muestra": k, "Ajuste al perfil": indice_ajuste(p, obj, FAM.pesos_atributos)} for k, p in perfiles.items()])
                st.dataframe(aj, hide_index=True, width="stretch",
                             column_config={"Ajuste al perfil": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f")})
                st.dataframe(medias.T.rename(index=CAT.nombre_atributo, columns=nom).round(1), width="stretch")

            st.markdown("#### ¿Qué atributos diferencian las muestras? (ANOVA muestra + catador)")
            an = estadistica.anova_atributos(df)
            if not an.empty:
                an["atributo"] = an["atributo"].map(CAT.nombre_atributo)
                st.dataframe(an.assign(**{"": an["discrimina"].map({True: "✅ difiere", False: "—"})}).drop(columns="discrimina").round(3),
                             hide_index=True, width="stretch")
            if medias.shape[0] >= 2:
                at_t = st.selectbox("Comparación de a pares (Tukey) para", atrs, format_func=CAT.nombre_atributo)
                tk = estadistica.tukey_atributo(df, at_t)
                if tk is not None:
                    tk["muestra_a"], tk["muestra_b"] = tk["muestra_a"].map(nom), tk["muestra_b"].map(nom)
                    st.dataframe(tk.round(3), hide_index=True, width="stretch")
                else:
                    st.caption("Faltan datos (≥ 2 evaluaciones por muestra).")

            st.markdown("#### Desempeño del panel")
            dp = estadistica.desempeno_panelistas(df)
            st.dataframe(dp.round(2), hide_index=True, width="stretch", column_config={
                "repetibilidad_sd": st.column_config.NumberColumn("Repetibilidad (sd, menor = mejor)", format="%.2f"),
                "atributos_que_discrimina_pct": st.column_config.NumberColumn("Atributos que discrimina %", format="%.0f"),
                "concordancia_r": st.column_config.NumberColumn("Concordancia con el panel (r)", format="%.2f"),
                "sesgo_medio": st.column_config.NumberColumn("Sesgo (puntúa +/−)", format="%+.2f")})
            st.caption("Repetibilidad sale de las réplicas. Concordancia < 0,5 o sesgo > ±1 sugiere reentrenar con referencias.")
            st.plotly_chart(px.box(df.assign(atributo=df["atributo"].map(CAT.nombre_atributo), muestra=df["muestra"].map(nom)),
                                   x="atributo", y="valor", color="muestra", height=380), width="stretch")

        elif s["tipo"] in ("triangular", "duo_trio"):
            n = len(resp)
            ac = sum(1 for r in resp if r["eleccion"] == "acierto")
            rd = estadistica.prueba_discriminativa(n, ac, s["tipo"])
            c = st.columns(4)
            c[0].metric("Catadores", n)
            c[1].metric("Aciertos", ac, f"mínimo {rd.minimo_para_significar}")
            c[2].metric("p-valor", f"{rd.p_valor:.3f}")
            c[3].metric("Discriminadores", f"{rd.proporcion_discriminadores * 100:.0f} %",
                        help=f"IC95: {rd.ic95_pd[0] * 100:.0f}–{rd.ic95_pd[1] * 100:.0f} %")
            (st.success if rd.significativa else st.info)(rd.conclusion)
            st.caption(f"Muestras: A = {nom('A')} · B = {nom('B')}")
            if any(r["comentario"] for r in resp):
                st.markdown("**Diferencias descritas:** " + " · ".join(r["comentario"] for r in resp if r["comentario"]))

        elif s["tipo"] == "preferencia":
            votos = pd.Series([r["eleccion"] for r in resp]).value_counts()
            a, b = [m["codigo"] for m in s["muestras"]]
            rp = estadistica.prueba_preferencia(int(votos.get(a, 0)), int(votos.get(b, 0)))
            c = st.columns(3)
            c[0].metric(f"Prefieren {nom(a)}", int(votos.get(a, 0)), f"{rp['pct_a']:.0f} %")
            c[1].metric(f"Prefieren {nom(b)}", int(votos.get(b, 0)))
            c[2].metric("p-valor (bilateral)", f"{rp['p_valor']:.3f}")
            (st.success if rp["significativa"] else st.info)(
                f"Preferencia significativa por {nom(a) if rp['ganador'] == 'A' else nom(b)}." if rp["significativa"]
                else "No hay preferencia significativa: seguí sumando catadores o tomalo como empate.")

        else:  # rubrica
            rub = CAT.rubricas[s["rubrica"]]
            nj = st.slider("Tamaño del jurado del concurso", 3, 15, 5)
            filas = []
            for m in s["muestras"]:
                pts = [r["puntaje_global"] for r in resp if r["muestra_codigo"] == m["codigo"]]
                rs = estadistica.resumen_puntajes(pts, CAT.medallas, rub.escala_max, nj)
                if rs["n"]:
                    filas.append({"Muestra": nom(m["codigo"]), "n": rs["n"], "Media": rs["media"], "sd": rs["sd"],
                                  "IC95": f"{rs['ic95'][0]:.2f}–{rs['ic95'][1]:.2f}", "Medalla esperada": rs["medalla_esperada"] or "—",
                                  **{f"P({k})": v for k, v in rs["prob_medalla"].items()}})
            st.dataframe(pd.DataFrame(filas).round(2), hide_index=True, width="stretch",
                         column_config={f"P({k})": st.column_config.ProgressColumn(min_value=0, max_value=1, format="percent") for k in CAT.medallas})
            crit = pd.DataFrame([{"Muestra": nom(r["muestra_codigo"]), **{rub.criterios[k]["nombre"]: v for k, v in r["rubrica"].items()}} for r in resp])
            st.plotly_chart(px.bar(crit.groupby("Muestra").mean(numeric_only=True).reset_index().melt(id_vars="Muestra"),
                                   x="variable", y="value", color="Muestra", barmode="group", height=340,
                                   labels={"variable": "Criterio", "value": "Puntaje medio"}), width="stretch")
            st.caption(f"Umbrales de medalla (configurables en familias_pro.yaml): "
                       + ", ".join(f"{k} ≥ {v * rub.escala_max:g}" for k, v in CAT.medallas.items())
                       + ". La probabilidad supone que el jurado puntúa parecido a tu panel: tomala como orientación.")
            for r in resp:
                if r["comentario"]:
                    st.markdown(f"> **{nom(r['muestra_codigo'])}** — {r['comentario']}")

        with st.expander("🗑️ Gestionar respuestas y sesión"):
            if resp:
                rid = st.selectbox("Respuesta", [r["id"] for r in resp],
                                   format_func=lambda i: next(f"#{r['id']} · {r['panelista']} · {r['muestra_codigo'] or r['eleccion']}" for r in resp if r["id"] == i))
                if st.button("Eliminar respuesta"):
                    R.eliminar_respuesta(rid)
                    st.rerun()
            if st.button("Eliminar sesión completa", type="secondary"):
                R.eliminar_sesion(s["id"])
                for k_ in ("sesion_activa", "sel_ses_carga", "sel_ses_res"):
                    ss.pop(k_, None)
                st.rerun()

# =====================================================================
# PANEL
# =====================================================================
with tabs[3]:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Catadores")
        pan = R.panelistas(solo_activos=False)
        if pan:
            st.dataframe(pd.DataFrame(pan)[["nombre", "experiencia", "activo"]], hide_index=True, width="stretch")
        with st.form("nuevo_pan", clear_on_submit=True):
            nn = st.text_input("Nombre")
            ex = st.selectbox("Perfil", ["entrenado", "bartender", "sommelier", "productor", "consumidor"])
            if st.form_submit_button("Agregar") and nn:
                R.agregar_panelista(nn, ex)
                st.rerun()
    with c2:
        st.markdown("#### ¿Cuántos catadores necesito?")
        t = st.selectbox("Prueba", ["triangular", "duo_trio", "pareada"])
        pd_ = st.slider("Diferencia a detectar (% de catadores que la notan)", 10, 80, 30, 5) / 100
        alfa = st.select_slider("Riesgo de falso positivo (α)", [0.01, 0.05, 0.10], 0.05)
        beta = st.select_slider("Riesgo de no detectarla (β)", [0.05, 0.10, 0.20, 0.30], 0.20)
        n = estadistica.panel_necesario(t, pd_, alfa, beta)
        st.metric("Catadores necesarios", n or "> 300")
        if n:
            st.caption(f"Con {n} catadores, la diferencia se declara si aciertan ≥ {estadistica.minimo_aciertos(n, estadistica.P_AZAR[t], alfa)}.")

# =====================================================================
# REFERENCIAS
# =====================================================================
with tabs[4]:
    st.markdown("Perfiles de referencia: un producto comercial que admirás, el ganador del año pasado o un perfil ideal propio. "
                "Se comparan en los radares y pueden usarse como objetivo en el optimizador.")
    for r in REFS:
        st.markdown(f"- **{r['nombre']}** — {r['notas'] or ''}")
    with st.form("nueva_ref"):
        n1, n2 = st.columns(2)
        nref = n1.text_input("Nombre de la referencia")
        nota = n2.text_input("Notas (de dónde sale este perfil)")
        base = st.selectbox("Partir de", ["Objetivo de la familia"] + [r["nombre"] for r in REFS])
        bp = FAM.perfil_objetivo if base == "Objetivo de la familia" else next(r["perfil"] for r in REFS if r["nombre"] == base)
        cols = st.columns(4)
        perfil = {a: cols[k % 4].slider(CAT.nombre_atributo(a), 0.0, 10.0, float(bp.get(a, 0.0)), 0.5, key=f"ref_{a}") for k, a in enumerate(ATR)}
        if st.form_submit_button("Guardar referencia", type="primary") and nref:
            R.guardar_referencia(nref, familia_k, perfil, nota)
            st.rerun()
