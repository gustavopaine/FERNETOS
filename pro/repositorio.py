"""
Persistencia de la capa Pro (SQLite, misma base que el resto de FernetOS).

Todas las tablas llevan prefijo `pro_` y se crean con CREATE IF NOT
EXISTS: instalar la v3 sobre una base existente no toca ni pierde nada.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from modules.core.db_manager import DatabaseManager
from pro.familias import catalogo
from pro.formulacion import Ingrediente, Insumos

ESTADOS_VERSION = ["borrador", "en_prueba", "candidata", "competencia", "descartada"]
ESTADOS_LOTE = [
    "planificado",
    "elaborado",
    "en_reposo",
    "filtrado",
    "embotellado",
    "liberado",
    "rechazado",
]
TIPOS_MEDICION = {
    "abv": "% vol",
    "densidad": "g/ml",
    "brix": "°Bx",
    "ph": "pH",
    "turbidez": "NTU",
    "color_abs420": "Abs 420 nm",
    "color_abs520": "Abs 520 nm",
    "temperatura": "°C",
    "volumen": "L",
    "prueba_frio": "1=ok / 0=turbio",
}
TIPOS_SESION = {
    "descriptiva": "Perfil descriptivo (atributos 0-10)",
    "triangular": "Triangular (¿cuál es distinta?)",
    "duo_trio": "Dúo-trío (¿cuál es igual a la referencia?)",
    "preferencia": "Preferencia pareada (A vs B)",
    "rubrica": "Simulacro de jurado (rúbrica de concurso)",
}

# Familia Pro -> nombre de familia en compatibilidad_familias (legado)
_MAPA_COMPAT = {
    "fernet": "fernet",
    "americano": "americano",
    "americano_vinico": "americano",
    "bitter_rojo": "campari",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pro_ingredientes (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'tintura',
    abv_pct REAL DEFAULT 70,
    azucar_g_l REAL DEFAULT 0,
    costo_por_litro REAL DEFAULT 0,
    grupo TEXT,
    dosis_min_ml_l REAL DEFAULT 0,
    dosis_max_ml_l REAL DEFAULT 60,
    dosis_ref_ml_l REAL DEFAULT 10,
    impacto_json TEXT DEFAULT '{}',
    tintura_id TEXT,
    notas TEXT DEFAULT '',
    activo INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS pro_config (
    clave TEXT PRIMARY KEY,
    valor_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pro_recetas (
    id TEXT PRIMARY KEY,
    familia TEXT NOT NULL,
    nombre TEXT NOT NULL,
    descripcion TEXT DEFAULT '',
    creada TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS pro_versiones (
    id TEXT PRIMARY KEY,
    receta_id TEXT NOT NULL REFERENCES pro_recetas(id) ON DELETE CASCADE,
    numero INTEGER NOT NULL,
    estado TEXT NOT NULL DEFAULT 'borrador',
    fecha TEXT NOT NULL,
    autor TEXT DEFAULT '',
    objetivo_json TEXT NOT NULL,
    dosis_json TEXT NOT NULL,
    insumos_json TEXT NOT NULL,
    perfil_objetivo_json TEXT DEFAULT '{}',
    perfil_predicho_json TEXT DEFAULT '{}',
    formula_json TEXT DEFAULT '[]',
    costo_l REAL DEFAULT 0,
    padre_id TEXT,
    notas TEXT DEFAULT '',
    UNIQUE(receta_id, numero)
);
CREATE TABLE IF NOT EXISTS pro_lotes (
    id TEXT PRIMARY KEY,
    codigo TEXT UNIQUE NOT NULL,
    version_id TEXT NOT NULL REFERENCES pro_versiones(id),
    volumen_l REAL NOT NULL,
    fecha_elaboracion TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'planificado',
    plan_json TEXT DEFAULT '[]',
    real_json TEXT DEFAULT '{}',
    ubicacion TEXT DEFAULT '',
    stock_descontado INTEGER DEFAULT 0,
    notas TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS pro_mediciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lote_id TEXT NOT NULL REFERENCES pro_lotes(id) ON DELETE CASCADE,
    fecha TEXT NOT NULL,
    tipo TEXT NOT NULL,
    valor REAL NOT NULL,
    unidad TEXT DEFAULT '',
    metodo TEXT DEFAULT '',
    notas TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS pro_eventos_lote (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lote_id TEXT NOT NULL REFERENCES pro_lotes(id) ON DELETE CASCADE,
    fecha TEXT NOT NULL,
    evento TEXT NOT NULL,
    detalle TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS pro_panelistas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT UNIQUE NOT NULL,
    experiencia TEXT DEFAULT 'entrenado',
    activo INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS pro_referencias (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    familia TEXT NOT NULL,
    perfil_json TEXT DEFAULT '{}',
    notas TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS pro_sesiones (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    fecha TEXT NOT NULL,
    tipo TEXT NOT NULL,
    familia TEXT,
    modo_servicio TEXT DEFAULT 'puro',
    rubrica TEXT,
    muestras_json TEXT NOT NULL DEFAULT '[]',
    config_json TEXT DEFAULT '{}',
    estado TEXT DEFAULT 'abierta',
    notas TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS pro_respuestas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sesion_id TEXT NOT NULL REFERENCES pro_sesiones(id) ON DELETE CASCADE,
    panelista TEXT NOT NULL,
    muestra_codigo TEXT,
    replica INTEGER DEFAULT 1,
    atributos_json TEXT DEFAULT '{}',
    rubrica_json TEXT DEFAULT '{}',
    puntaje_global REAL,
    eleccion TEXT,
    comentario TEXT DEFAULT '',
    fecha TEXT
);
CREATE TABLE IF NOT EXISTS pro_postulaciones (
    id TEXT PRIMARY KEY,
    concurso TEXT NOT NULL,
    categoria TEXT DEFAULT '',
    familia TEXT NOT NULL,
    fecha_limite TEXT,
    lote_id TEXT,
    version_id TEXT,
    rubrica TEXT,
    abv_declarado REAL,
    checklist_json TEXT DEFAULT '{}',
    estado TEXT DEFAULT 'preparando',
    resultado TEXT DEFAULT '',
    notas TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_pro_versiones_receta ON pro_versiones(receta_id);
CREATE INDEX IF NOT EXISTS idx_pro_lotes_version ON pro_lotes(version_id);
CREATE INDEX IF NOT EXISTS idx_pro_mediciones_lote ON pro_mediciones(lote_id);
CREATE INDEX IF NOT EXISTS idx_pro_respuestas_sesion ON pro_respuestas(sesion_id);
"""


def nuevo_id(prefijo: str) -> str:
    return f"{prefijo}-{datetime.now():%y%m%d}-{uuid.uuid4().hex[:4].upper()}"


def _j(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def _l(s, default=None):
    if s in (None, ""):
        return default
    return json.loads(s)


class RepoPro:
    def __init__(self, db: DatabaseManager):
        self.db = db
        with db.get_connection() as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    # ---------------- Ingredientes ----------------
    def guardar_ingrediente(self, ing: Ingrediente) -> None:
        self.db.ejecutar(
            """INSERT OR REPLACE INTO pro_ingredientes
            (id, nombre, tipo, abv_pct, azucar_g_l, costo_por_litro, grupo,
             dosis_min_ml_l, dosis_max_ml_l, dosis_ref_ml_l, impacto_json, tintura_id, notas, activo)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
            (
                ing.id, ing.nombre, ing.tipo, ing.abv_pct, ing.azucar_g_l, ing.costo_por_litro,
                ing.grupo, ing.dosis_min_ml_l, ing.dosis_max_ml_l, ing.dosis_ref_ml_l,
                _j(ing.impacto), ing.tintura_id, ing.notas,
            ),
        )

    def desactivar_ingrediente(self, ing_id: str) -> None:
        self.db.ejecutar("UPDATE pro_ingredientes SET activo = 0 WHERE id = ?", (ing_id,))

    def ingredientes(self, familia: Optional[str] = None, incluir_inactivos: bool = False) -> List[Ingrediente]:
        """Ingredientes con stock en vivo desde la tabla de tinturas y, si se
        pasa `familia`, dosis mín./máx. de compatibilidad_familias."""
        filas = self.db.ejecutar(
            """SELECT i.*, t.volumen_disponible_ml AS stock_t, t.estado AS estado_t
               FROM pro_ingredientes i LEFT JOIN tinturas t ON t.id = i.tintura_id
               WHERE (? = 1 OR i.activo = 1) ORDER BY i.tipo, i.nombre""",
            (1 if incluir_inactivos else 0,),
        )
        compat = {}
        fam_legacy = _MAPA_COMPAT.get(familia or "")
        if fam_legacy:
            for c in self.db.ejecutar(
                "SELECT tintura_id, dosis_min_ml_l, dosis_max_ml_l FROM compatibilidad_familias WHERE familia = ?",
                (fam_legacy,),
            ):
                compat[c["tintura_id"]] = c
        out = []
        for f in filas:
            ing = Ingrediente(
                id=f["id"], nombre=f["nombre"], tipo=f["tipo"], abv_pct=f["abv_pct"] or 0.0,
                azucar_g_l=f["azucar_g_l"] or 0.0, costo_por_litro=f["costo_por_litro"] or 0.0,
                grupo=f["grupo"], stock_ml=f["stock_t"] if f["tintura_id"] else None,
                dosis_min_ml_l=f["dosis_min_ml_l"] or 0.0, dosis_max_ml_l=f["dosis_max_ml_l"] or 60.0,
                impacto=_l(f["impacto_json"], {}), dosis_ref_ml_l=f["dosis_ref_ml_l"] or 10.0,
                tintura_id=f["tintura_id"], notas=f["notas"] or "",
            )
            c = compat.get(f["tintura_id"])
            if c:
                if c["dosis_min_ml_l"] is not None:
                    ing.dosis_min_ml_l = c["dosis_min_ml_l"]
                if c["dosis_max_ml_l"] is not None:
                    ing.dosis_max_ml_l = c["dosis_max_ml_l"]
            out.append(ing)
        return out

    def sincronizar_tinturas(self) -> int:
        """Crea un ingrediente Pro por cada tintura que todavía no tenga uno.
        Devuelve cuántos creó."""
        cat = catalogo()
        existentes = {
            r["tintura_id"] for r in self.db.ejecutar("SELECT tintura_id FROM pro_ingredientes WHERE tintura_id IS NOT NULL")
        }
        filas = self.db.ejecutar(
            """SELECT t.id, t.nombre, t.grupo_funcional, t.alcohol_medido, p.abv_objetivo
               FROM tinturas t LEFT JOIN parametros_extraccion p ON p.tintura_id = t.id"""
        )
        n = 0
        for f in filas:
            if f["id"] in existentes:
                continue
            abv = f["alcohol_medido"] or f["abv_objetivo"] or 70.0
            self.guardar_ingrediente(
                Ingrediente(
                    id=f"I-{f['id']}", nombre=f["nombre"], tipo="tintura", abv_pct=float(abv),
                    grupo=f["grupo_funcional"], impacto=cat.impacto_grupo(f["grupo_funcional"]),
                    dosis_ref_ml_l=cat.dosis_ref_ml_l, tintura_id=f["id"],
                )
            )
            n += 1
        return n

    # ---------------- Config / insumos ----------------
    def insumos(self) -> Insumos:
        r = self.db.ejecutar_una_fila("SELECT valor_json FROM pro_config WHERE clave = 'insumos'")
        if not r:
            return Insumos()
        d = _l(r["valor_json"], {})
        return Insumos(**{
            k: (float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v)
            for k, v in d.items() if k in Insumos.__dataclass_fields__
        })

    def guardar_insumos(self, ins: Insumos) -> None:
        self.db.ejecutar(
            "INSERT OR REPLACE INTO pro_config (clave, valor_json) VALUES ('insumos', ?)",
            (_j(ins.__dict__),),
        )

    def config(self, clave: str, default=None):
        r = self.db.ejecutar_una_fila("SELECT valor_json FROM pro_config WHERE clave = ?", (clave,))
        return _l(r["valor_json"], default) if r else default

    def guardar_config(self, clave: str, valor) -> None:
        self.db.ejecutar(
            "INSERT OR REPLACE INTO pro_config (clave, valor_json) VALUES (?, ?)", (clave, _j(valor))
        )

    # ---------------- Recetas y versiones ----------------
    def crear_receta(self, familia: str, nombre: str, descripcion: str = "") -> str:
        rid = nuevo_id("R")
        self.db.insertar(
            "pro_recetas",
            {"id": rid, "familia": familia, "nombre": nombre, "descripcion": descripcion,
             "creada": datetime.now().isoformat(timespec="seconds")},
        )
        return rid

    def recetas(self, familia: Optional[str] = None) -> List[Dict]:
        q = """SELECT r.*, COUNT(v.id) AS n_versiones, MAX(v.numero) AS ultima
               FROM pro_recetas r LEFT JOIN pro_versiones v ON v.receta_id = r.id"""
        params: tuple = ()
        if familia:
            q += " WHERE r.familia = ?"
            params = (familia,)
        return self.db.ejecutar(q + " GROUP BY r.id ORDER BY r.creada DESC", params)

    def receta(self, receta_id: str) -> Optional[Dict]:
        return self.db.ejecutar_una_fila("SELECT * FROM pro_recetas WHERE id = ?", (receta_id,))

    def eliminar_receta(self, receta_id: str) -> None:
        self.db.eliminar_filas("pro_recetas", "id = ?", (receta_id,))

    def guardar_version(
        self,
        receta_id: str,
        objetivo: Dict,
        dosis: Dict[str, float],
        insumos: Insumos,
        perfil_objetivo: Dict,
        perfil_predicho: Dict,
        formula: List[Dict],
        costo_l: float,
        notas: str = "",
        autor: str = "",
        estado: str = "borrador",
        padre_id: Optional[str] = None,
    ) -> str:
        n = self.db.ejecutar_una_fila(
            "SELECT COALESCE(MAX(numero), 0) AS n FROM pro_versiones WHERE receta_id = ?", (receta_id,)
        )["n"] + 1
        vid = f"{receta_id}-v{n}"
        self.db.insertar(
            "pro_versiones",
            {
                "id": vid, "receta_id": receta_id, "numero": n, "estado": estado,
                "fecha": datetime.now().isoformat(timespec="seconds"), "autor": autor,
                "objetivo_json": _j(objetivo), "dosis_json": _j(dosis), "insumos_json": _j(insumos.__dict__),
                "perfil_objetivo_json": _j(perfil_objetivo), "perfil_predicho_json": _j(perfil_predicho),
                "formula_json": _j(formula), "costo_l": costo_l, "padre_id": padre_id, "notas": notas,
            },
        )
        return vid

    @staticmethod
    def _decodificar_version(v: Dict) -> Dict:
        v = dict(v)
        for k in ("objetivo", "dosis", "insumos", "perfil_objetivo", "perfil_predicho", "formula"):
            v[k] = _l(v.pop(f"{k}_json"), {} if k != "formula" else [])
        return v

    def versiones(self, receta_id: Optional[str] = None) -> List[Dict]:
        q = """SELECT v.*, r.nombre AS receta, r.familia FROM pro_versiones v
               JOIN pro_recetas r ON r.id = v.receta_id"""
        params: tuple = ()
        if receta_id:
            q += " WHERE v.receta_id = ?"
            params = (receta_id,)
        return [self._decodificar_version(v) for v in self.db.ejecutar(q + " ORDER BY v.fecha DESC, v.numero DESC", params)]

    def version(self, version_id: str) -> Optional[Dict]:
        v = self.db.ejecutar_una_fila(
            """SELECT v.*, r.nombre AS receta, r.familia FROM pro_versiones v
               JOIN pro_recetas r ON r.id = v.receta_id WHERE v.id = ?""",
            (version_id,),
        )
        return self._decodificar_version(v) if v else None

    def cambiar_estado_version(self, version_id: str, estado: str) -> None:
        self.db.ejecutar("UPDATE pro_versiones SET estado = ? WHERE id = ?", (estado, version_id))

    # ---------------- Lotes ----------------
    def crear_lote(self, version_id: str, volumen_l: float, fecha: str, plan: List[Dict], notas: str = "") -> str:
        lid = nuevo_id("L")
        n = self.db.ejecutar_una_fila("SELECT COUNT(*) AS n FROM pro_lotes")["n"] + 1
        codigo = f"L{datetime.now():%y%m}-{n:03d}"
        self.db.insertar(
            "pro_lotes",
            {"id": lid, "codigo": codigo, "version_id": version_id, "volumen_l": volumen_l,
             "fecha_elaboracion": fecha, "estado": "planificado", "plan_json": _j(plan), "notas": notas},
        )
        self.registrar_evento(lid, "creado", f"Lote planificado de {volumen_l:g} L")
        return lid

    def lotes(self, version_id: Optional[str] = None) -> List[Dict]:
        q = """SELECT l.*, v.numero, v.receta_id, r.nombre AS receta, r.familia
               FROM pro_lotes l JOIN pro_versiones v ON v.id = l.version_id
               JOIN pro_recetas r ON r.id = v.receta_id"""
        params: tuple = ()
        if version_id:
            q += " WHERE l.version_id = ?"
            params = (version_id,)
        out = []
        for l in self.db.ejecutar(q + " ORDER BY l.fecha_elaboracion DESC", params):
            l["plan"] = _l(l.pop("plan_json"), [])
            l["real"] = _l(l.pop("real_json"), {})
            out.append(l)
        return out

    def lote(self, lote_id: str) -> Optional[Dict]:
        return next((l for l in self.lotes() if l["id"] == lote_id), None)

    def actualizar_lote(self, lote_id: str, **campos) -> None:
        datos = {}
        for k, v in campos.items():
            datos[f"{k}_json" if k in ("plan", "real") else k] = _j(v) if k in ("plan", "real") else v
        self.db.actualizar("pro_lotes", datos, "id = ?", (lote_id,))
        if "estado" in campos:
            self.registrar_evento(lote_id, "estado", f"Nuevo estado: {campos['estado']}")

    def registrar_evento(self, lote_id: str, evento: str, detalle: str = "", fecha: Optional[str] = None) -> None:
        self.db.insertar(
            "pro_eventos_lote",
            {"lote_id": lote_id, "fecha": fecha or datetime.now().isoformat(timespec="seconds"),
             "evento": evento, "detalle": detalle},
        )

    def eventos(self, lote_id: str) -> List[Dict]:
        return self.db.ejecutar("SELECT * FROM pro_eventos_lote WHERE lote_id = ? ORDER BY fecha", (lote_id,))

    def agregar_medicion(self, lote_id: str, tipo: str, valor: float, fecha: Optional[str] = None,
                         metodo: str = "", notas: str = "") -> int:
        return self.db.insertar(
            "pro_mediciones",
            {"lote_id": lote_id, "fecha": fecha or datetime.now().isoformat(timespec="seconds"),
             "tipo": tipo, "valor": valor, "unidad": TIPOS_MEDICION.get(tipo, ""), "metodo": metodo, "notas": notas},
        )

    def mediciones(self, lote_id: str) -> List[Dict]:
        return self.db.ejecutar("SELECT * FROM pro_mediciones WHERE lote_id = ? ORDER BY fecha", (lote_id,))

    def eliminar_medicion(self, med_id: int) -> None:
        self.db.eliminar_filas("pro_mediciones", "id = ?", (med_id,))

    def descontar_stock(self, lote_id: str, consumos_ml: Dict[str, float]) -> List[str]:
        """Descuenta de tinturas.volumen_disponible_ml (tintura_id -> ml)."""
        lote = self.lote(lote_id)
        if lote and lote["stock_descontado"]:
            return ["El stock de este lote ya se había descontado."]
        msgs = []
        for tid, ml in consumos_ml.items():
            fila = self.db.ejecutar_una_fila("SELECT nombre, volumen_disponible_ml FROM tinturas WHERE id = ?", (tid,))
            if not fila:
                continue
            nuevo = max((fila["volumen_disponible_ml"] or 0.0) - ml, 0.0)
            self.db.ejecutar("UPDATE tinturas SET volumen_disponible_ml = ? WHERE id = ?", (nuevo, tid))
            msgs.append(f"{fila['nombre']}: −{ml:,.0f} ml (quedan {nuevo:,.0f} ml)")
        self.db.ejecutar("UPDATE pro_lotes SET stock_descontado = 1 WHERE id = ?", (lote_id,))
        self.registrar_evento(lote_id, "stock", "; ".join(msgs) or "Sin tinturas vinculadas")
        return msgs

    # ---------------- Panel sensorial ----------------
    def panelistas(self, solo_activos: bool = True) -> List[Dict]:
        q = "SELECT * FROM pro_panelistas" + (" WHERE activo = 1" if solo_activos else "")
        return self.db.ejecutar(q + " ORDER BY nombre")

    def agregar_panelista(self, nombre: str, experiencia: str = "entrenado") -> None:
        self.db.ejecutar(
            "INSERT OR IGNORE INTO pro_panelistas (nombre, experiencia) VALUES (?, ?)", (nombre.strip(), experiencia)
        )

    def referencias(self, familia: Optional[str] = None) -> List[Dict]:
        q, p = "SELECT * FROM pro_referencias", ()
        if familia:
            q, p = q + " WHERE familia = ?", (familia,)
        out = []
        for r in self.db.ejecutar(q + " ORDER BY nombre", p):
            r["perfil"] = _l(r.pop("perfil_json"), {})
            out.append(r)
        return out

    def guardar_referencia(self, nombre: str, familia: str, perfil: Dict, notas: str = "", ref_id: Optional[str] = None) -> str:
        rid = ref_id or nuevo_id("REF")
        self.db.ejecutar(
            "INSERT OR REPLACE INTO pro_referencias (id, nombre, familia, perfil_json, notas) VALUES (?,?,?,?,?)",
            (rid, nombre, familia, _j(perfil), notas),
        )
        return rid

    def crear_sesion(self, nombre: str, tipo: str, familia: str, muestras: List[Dict],
                     modo_servicio: str = "puro", rubrica: Optional[str] = None,
                     config: Optional[Dict] = None, fecha: Optional[str] = None, notas: str = "") -> str:
        sid = nuevo_id("S")
        self.db.insertar(
            "pro_sesiones",
            {"id": sid, "nombre": nombre, "fecha": fecha or datetime.now().isoformat(timespec="seconds"),
             "tipo": tipo, "familia": familia, "modo_servicio": modo_servicio, "rubrica": rubrica,
             "muestras_json": _j(muestras), "config_json": _j(config or {}), "notas": notas},
        )
        return sid

    def sesiones(self, familia: Optional[str] = None) -> List[Dict]:
        q, p = "SELECT s.*, (SELECT COUNT(*) FROM pro_respuestas r WHERE r.sesion_id = s.id) AS n_respuestas FROM pro_sesiones s", ()
        if familia:
            q, p = q + " WHERE s.familia = ?", (familia,)
        out = []
        for s in self.db.ejecutar(q + " ORDER BY s.fecha DESC", p):
            s["muestras"] = _l(s.pop("muestras_json"), [])
            s["config"] = _l(s.pop("config_json"), {})
            out.append(s)
        return out

    def sesion(self, sesion_id: str) -> Optional[Dict]:
        return next((s for s in self.sesiones() if s["id"] == sesion_id), None)

    def cerrar_sesion(self, sesion_id: str, estado: str = "cerrada") -> None:
        self.db.ejecutar("UPDATE pro_sesiones SET estado = ? WHERE id = ?", (estado, sesion_id))

    def eliminar_sesion(self, sesion_id: str) -> None:
        self.db.eliminar_filas("pro_sesiones", "id = ?", (sesion_id,))

    def agregar_respuesta(self, sesion_id: str, panelista: str, muestra_codigo: Optional[str] = None,
                          atributos: Optional[Dict] = None, rubrica: Optional[Dict] = None,
                          puntaje_global: Optional[float] = None, eleccion: Optional[str] = None,
                          replica: int = 1, comentario: str = "") -> int:
        return self.db.insertar(
            "pro_respuestas",
            {"sesion_id": sesion_id, "panelista": panelista, "muestra_codigo": muestra_codigo,
             "replica": replica, "atributos_json": _j(atributos or {}), "rubrica_json": _j(rubrica or {}),
             "puntaje_global": puntaje_global, "eleccion": eleccion, "comentario": comentario,
             "fecha": datetime.now().isoformat(timespec="seconds")},
        )

    def respuestas(self, sesion_id: str) -> List[Dict]:
        out = []
        for r in self.db.ejecutar("SELECT * FROM pro_respuestas WHERE sesion_id = ? ORDER BY id", (sesion_id,)):
            r["atributos"] = _l(r.pop("atributos_json"), {})
            r["rubrica"] = _l(r.pop("rubrica_json"), {})
            out.append(r)
        return out

    def eliminar_respuesta(self, resp_id: int) -> None:
        self.db.eliminar_filas("pro_respuestas", "id = ?", (resp_id,))

    # ---------------- Competencia ----------------
    def guardar_postulacion(self, datos: Dict) -> str:
        pid = datos.get("id") or nuevo_id("P")
        d = dict(datos)
        d["id"] = pid
        d["checklist_json"] = _j(d.pop("checklist", {}))
        cols = ", ".join(d.keys())
        self.db.ejecutar(
            f"INSERT OR REPLACE INTO pro_postulaciones ({cols}) VALUES ({', '.join('?' * len(d))})",
            tuple(d.values()),
        )
        return pid

    def postulaciones(self) -> List[Dict]:
        out = []
        for p in self.db.ejecutar("SELECT * FROM pro_postulaciones ORDER BY fecha_limite"):
            p["checklist"] = _l(p.pop("checklist_json"), {})
            out.append(p)
        return out

    def eliminar_postulacion(self, pid: str) -> None:
        self.db.eliminar_filas("pro_postulaciones", "id = ?", (pid,))
