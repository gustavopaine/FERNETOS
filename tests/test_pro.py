"""Tests de la capa Pro (FernetOS 3)."""

import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from modules.core.db_manager import DatabaseManager
from pro import calidad, competencia, estadistica, fisica
from pro.familias import cargar_catalogo, catalogo
from pro.fisica import Liquido
from pro.formulacion import Ingrediente, Insumos, Objetivo, resolver_formula, validar_contra_familia
from pro.modelo_sensorial import Contexto, Observacion, calibrar, indice_ajuste, optimizar, predecir
from pro.repositorio import RepoPro


# ------------------------------ física ------------------------------
def test_densidades_de_referencia():
    assert fisica.densidad_hidroalcoholica(40) == pytest.approx(0.9481, abs=5e-4)
    assert fisica.densidad_hidroalcoholica(96) == pytest.approx(0.8074, abs=5e-4)
    assert fisica.densidad_hidroalcoholica(0) == pytest.approx(0.9982, abs=1e-4)


def test_contraccion_etanol_agua():
    r = fisica.mezclar([Liquido("et", 52, 100), Liquido("agua", 48, 0)])
    assert 96.0 < r.volumen_ml < 96.8
    assert r.contraccion_ml > 3


def test_ida_y_vuelta_densidad_azucar_abv():
    d = fisica.densidad_producto(40, 150)
    assert fisica.azucar_desde_densidad(d, 40) == pytest.approx(150, abs=0.01)
    assert fisica.abv_desde_densidad(d, 150) == pytest.approx(40, abs=0.01)


def test_obscuracion_positiva_en_licor_poco_dulce():
    obs = fisica.obscuracion(30, 40)
    assert obs is not None and obs > 0


def test_brix_jarabe():
    assert fisica.brix_por_proporcion(2, 1) == pytest.approx(66.67, abs=0.01)
    assert fisica.densidad_relativa_por_brix(20) == pytest.approx(1.0829, abs=5e-4)


def test_dilucion_96_a_40_mas_agua_que_regla_de_tres():
    agua = fisica.dilucion(1000, 96, 40)
    assert agua > 1400  # regla de tres daría 1400 ml
    assert agua == pytest.approx(1470, abs=15)


# ------------------------------ solver ------------------------------
def _tinturas():
    cat = catalogo()
    return [
        Ingrediente("A", "Amargos", abv_pct=70, grupo="amargos_estructurales",
                    impacto=cat.impacto_grupo("amargos_estructurales"), costo_por_litro=20000, dosis_max_ml_l=40),
        Ingrediente("M", "Menta", abv_pct=70, grupo="aromatica_alta",
                    impacto=cat.impacto_grupo("aromatica_alta"), costo_por_litro=15000, dosis_max_ml_l=40),
        Ingrediente("E", "Especias", abv_pct=70, grupo="especias_calidas",
                    impacto=cat.impacto_grupo("especias_calidas"), costo_por_litro=18000, dosis_max_ml_l=30),
        Ingrediente("C", "Cítricos", abv_pct=70, grupo="citricos",
                    impacto=cat.impacto_grupo("citricos"), costo_por_litro=8000, dosis_max_ml_l=30),
    ]


@pytest.mark.parametrize("forma", ["seca", "jarabe"])
def test_solver_cumple_objetivo_exacto_con_contraccion(forma):
    obj = Objetivo(volumen_l=10, abv_pct=40, azucar_g_l=150)
    r = resolver_formula(obj, _tinturas(), {"A": 25, "M": 18, "E": 12, "C": 8}, Insumos(forma_azucar=forma))
    assert r.factible, r.avisos
    assert r.mezcla.volumen_ml == pytest.approx(10000, abs=0.5)
    assert r.mezcla.abv_pct == pytest.approx(40, abs=0.01)
    assert r.mezcla.azucar_g_l == pytest.approx(150, abs=0.1)
    assert r.contraccion_ml > 50


def test_solver_vinico_usa_vino():
    obj = Objetivo(volumen_l=5, abv_pct=16, azucar_g_l=150, vino_pct=75)
    r = resolver_formula(obj, [], {}, Insumos(vino_abv=12, vino_azucar_g_l=4))
    assert r.factible
    assert r.linea("vino_base").volumen_ml == pytest.approx(3750)
    assert r.mezcla.abv_pct == pytest.approx(16, abs=0.01)


def test_solver_detecta_infactible():
    obj = Objetivo(volumen_l=1, abv_pct=5, azucar_g_l=100)
    r = resolver_formula(obj, _tinturas(), {"A": 100})
    assert not r.factible


def test_solver_avisa_stock_insuficiente():
    ings = _tinturas()
    ings[0].stock_ml = 50
    r = resolver_formula(Objetivo(10, 40, 150), ings, {"A": 25})
    assert any("Stock insuficiente" in a for a in r.avisos)


def test_validar_contra_familia():
    fam = catalogo().familia("vermut_rosso")
    avisos = validar_contra_familia(Objetivo(1, 40, 500), fam)
    assert len(avisos) == 3


def test_catalogo_tiene_familias_pedidas():
    cat = cargar_catalogo()
    for f in ["fernet", "americano", "americano_vinico", "bitter_rojo", "vermut_rosso", "vermut_blanco", "amaro"]:
        assert f in cat.familias
        assert set(cat.familias[f].perfil_objetivo) == set(cat.claves_atributos)


# ---------------------------- modelo sensorial ----------------------------
def test_mas_amargos_sube_amargor():
    cat = catalogo()
    ctx = Contexto(150, 40)
    p1 = predecir(_tinturas(), {"A": 10}, ctx, cat.claves_atributos)
    p2 = predecir(_tinturas(), {"A": 30}, ctx, cat.claves_atributos)
    assert p2["amargor"] > p1["amargor"]


def test_optimizador_mejora_ajuste_y_respeta_limites():
    cat = catalogo()
    fam = cat.familia("fernet")
    ctx = Contexto(150, 40)
    ings = _tinturas()
    inicial = {"A": 2, "M": 2, "E": 2, "C": 2}
    antes = indice_ajuste(predecir(ings, inicial, ctx, cat.claves_atributos), fam.perfil_objetivo, fam.pesos_atributos)
    r = optimizar(ings, fam.perfil_objetivo, ctx, fam.pesos_atributos, inicial)
    assert r.ajuste > antes
    for i in ings:
        assert i.dosis_min_ml_l - 1e-6 <= r.dosis_ml_l[i.id] <= i.dosis_max_ml_l + 1e-6


def test_optimizador_respeta_stock():
    cat = catalogo()
    ings = _tinturas()
    ings[0].stock_ml = 100  # 100 ml para 20 L -> máx 5 ml/L
    r = optimizar(ings, cat.familia("fernet").perfil_objetivo, Contexto(150, 40), volumen_l=20)
    assert r.dosis_ml_l["A"] <= 5.0 + 1e-6


def test_calibracion_reduce_error():
    cat = catalogo()
    atrs = cat.claves_atributos
    ings = _tinturas()
    verdad = [Ingrediente(**{**i.to_dict(), "impacto": {k: v * 1.8 for k, v in i.impacto.items()}}) for i in ings]
    obs = []
    for d in [{"A": 10, "M": 5}, {"A": 20, "M": 10, "E": 5}, {"A": 30, "C": 10}, {"M": 20, "E": 15}, {"A": 15, "M": 15, "E": 10, "C": 10}]:
        ctx = Contexto(150, 40)
        obs.append(Observacion(d, ctx, predecir(verdad, d, ctx, atrs)))
    r = calibrar(ings, obs, atrs, fuerza_prior=0.05)
    assert r.error_medio_despues < r.error_medio_antes


# ------------------------------ calidad ------------------------------
def test_correccion_baja_abv_con_agua():
    c = calidad.calcular_correccion(10, 41.0, 150, 40.0, 150)
    assert c.factible
    assert c.agua_ml > 0 and c.alcohol_ml == 0
    assert c.abv_final == pytest.approx(40, abs=0.05)


def test_correccion_sube_abv_con_alcohol():
    c = calidad.calcular_correccion(10, 39.0, 150, 40.0, 150)
    assert c.factible and c.alcohol_ml > 0


def test_resultado_elaboracion_detecta_desvio():
    obj = Objetivo(10, 40, 150)
    r = resolver_formula(obj, _tinturas(), {"A": 25})
    plan = r.como_tabla()
    alcohol = next(l for l in plan if l["rol"] == "alcohol_base")
    real = {alcohol["componente"]: alcohol["volumen_ml"] * 0.97}
    res = calidad.resultado_elaboracion(plan, real)
    assert res.abv_pct < 39.5
    exacto = calidad.resultado_elaboracion(plan, {})
    assert exacto.abv_pct == pytest.approx(40, abs=0.01)


def test_evaluar_lote_semaforo():
    fam = catalogo().familia("fernet")
    version = {"objetivo": {"abv_pct": 40, "azucar_g_l": 150}}
    lote = {"fecha_elaboracion": (date.today() - timedelta(days=90)).isoformat(), "volumen_l": 10}
    d = fisica.densidad_producto(40.1, 152)
    meds = [{"fecha": "2026-01-01", "tipo": "abv", "valor": 40.1},
            {"fecha": "2026-01-01", "tipo": "densidad", "valor": d},
            {"fecha": "2026-01-01", "tipo": "turbidez", "valor": 9}]
    ch = {c.nombre: c for c in calidad.evaluar_lote(lote, version, fam, meds)}
    assert ch["ABV"].estado == calidad.OK
    assert ch["Azúcar"].estado == calidad.OK
    assert ch["Turbidez"].estado == calidad.FALLA
    assert ch["Reposo / maduración"].estado == calidad.OK


# ----------------------------- estadística -----------------------------
def test_triangular_significativa():
    r = estadistica.prueba_discriminativa(24, 14, "triangular")
    assert r.significativa
    r2 = estadistica.prueba_discriminativa(24, 9, "triangular")
    assert not r2.significativa
    assert estadistica.minimo_aciertos(24, 1 / 3) == 13  # tabla ISO 4120, α=0.05


def test_panel_necesario_crece_con_pd_chico():
    assert estadistica.panel_necesario("triangular", 0.2) > estadistica.panel_necesario("triangular", 0.5)


def test_anova_detecta_diferencia():
    resp = []
    for p in ["Ana", "Beto", "Caro", "Dani"]:
        for rep in (1, 2):
            resp.append({"panelista": p, "muestra_codigo": "X", "replica": rep, "atributos": {"amargor": 8 + 0.1 * rep}})
            resp.append({"panelista": p, "muestra_codigo": "Y", "replica": rep, "atributos": {"amargor": 4 + 0.2 * rep}})
    df = estadistica.tabla_descriptiva(resp, ["amargor"])
    an = estadistica.anova_atributos(df)
    assert bool(an.iloc[0]["discrimina"])
    assert estadistica.tukey_atributo(df, "amargor") is not None
    assert len(estadistica.desempeno_panelistas(df)) == 4


def test_resumen_puntajes_medalla():
    r = estadistica.resumen_puntajes([9.2, 9.0, 9.4, 8.9, 9.1], {"oro": 0.9, "plata": 0.8}, 10)
    assert r["medalla_esperada"] == "oro"
    assert r["prob_medalla"]["plata"] > 0.9


# ---------------------------- repositorio ----------------------------
@pytest.fixture
def repo(tmp_path):
    db = DatabaseManager(db_path=str(tmp_path / "t.db"), schema_path=str(tmp_path / "schema" / "s.sql"))
    return RepoPro(db)


def test_repo_flujo_completo(repo):
    for i in _tinturas():
        repo.guardar_ingrediente(i)
    assert len(repo.ingredientes()) == 4
    rid = repo.crear_receta("fernet", "Fernet Competición")
    r = resolver_formula(Objetivo(10, 40, 150), _tinturas(), {"A": 25})
    v1 = repo.guardar_version(rid, {"abv_pct": 40, "azucar_g_l": 150, "volumen_l": 10}, {"A": 25}, Insumos(),
                              {}, {}, r.como_tabla(), r.costo_por_litro)
    v2 = repo.guardar_version(rid, {"abv_pct": 40, "azucar_g_l": 150, "volumen_l": 10}, {"A": 27}, Insumos(),
                              {}, {}, r.como_tabla(), r.costo_por_litro, padre_id=v1)
    assert repo.version(v2)["numero"] == 2
    lid = repo.crear_lote(v2, 10, date.today().isoformat(), r.como_tabla())
    repo.agregar_medicion(lid, "abv", 40.05)
    assert len(repo.mediciones(lid)) == 1
    sid = repo.crear_sesion("Cata 1", "descriptiva", "fernet", [{"codigo": "482", "lote_id": lid}])
    repo.agregar_respuesta(sid, "Ana", "482", atributos={"amargor": 7})
    assert repo.sesiones()[0]["n_respuestas"] == 1
    pid = repo.guardar_postulacion({"concurso": "Concurso X", "familia": "fernet", "lote_id": lid,
                                    "checklist": {"Etiqueta": True}})
    assert repo.postulaciones()[0]["checklist"]["Etiqueta"] is True
    assert pid


def test_sincronizar_tinturas(repo):
    repo.db.insertar("tinturas", {"id": "T-1", "nombre": "Genciana", "grupo_funcional": "amargos_estructurales",
                                  "peso_materia_seca_g": 100, "volumen_alcohol_ml": 500,
                                  "fecha_inicio": "2026-01-01", "volumen_disponible_ml": 800})
    assert repo.sincronizar_tinturas() == 1
    assert repo.sincronizar_tinturas() == 0
    ing = repo.ingredientes()[0]
    assert ing.stock_ml == 800 and ing.impacto.get("amargor", 0) > 0


def test_checklist_competencia(repo):
    fam = catalogo().familia("fernet")
    lote = {"fecha_elaboracion": (date.today() - timedelta(days=100)).isoformat(), "volumen_l": 10, "estado": "liberado"}
    version = {"objetivo": {"abv_pct": 40, "azucar_g_l": 150}}
    meds = [{"fecha": "2026-01-01", "tipo": "abv", "valor": 40.0}]
    post = {"fecha_limite": (date.today() + timedelta(days=30)).isoformat(), "abv_declarado": 40.0}
    ch = competencia.checklist_automatico(post, lote, version, fam, meds, otros_lotes_abv=[40.1], n_respuestas_panel=8)
    nombres = {c.nombre: c.estado for c in ch}
    assert nombres["ABV declarado vs. medido"] == calidad.OK
    assert nombres["Reposo cumplido a la fecha límite"] == calidad.OK
    assert nombres["Validación con panel"] == calidad.OK


def test_microajuste_mejora_ajuste():
    cat = catalogo()
    fam = cat.familia("fernet")
    ctx = Contexto(150, 40)
    actual = {"A": 15, "M": 10, "E": 8, "C": 5}
    medido = dict(fam.perfil_objetivo)
    medido["amargor"] -= 2.0
    medido["mentolado"] -= 1.5
    m = competencia.sugerir_microajuste(_tinturas(), actual, medido, fam.perfil_objetivo, ctx, fam.pesos_atributos)
    assert m.ajuste_esperado > m.ajuste_actual
    assert m.deltas["A"] > 0
