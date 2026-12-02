# Changelog

## 3.0.0 · FernetOS 3 (capa Pro)

Nueva capa profesional para **preparar productos para competencia**:
fernet, americano (infusión y base vínica), bitter rojo, vermut rosso,
vermut blanco y un amaro genérico configurable. Los módulos anteriores
siguen intactos en "Módulos clásicos".

### Arranque
- `streamlit run app.py` ahora abre una navegación por secciones:
  **FernetOS 3** (Inicio, Formulador Pro, Producción y calidad,
  Laboratorio sensorial, Preparación para competencia) y **Módulos
  clásicos** (la app v2 completa + Documentación).
- La app v2 se movió a `app_clasico.py` sin cambios funcionales.
- `python inicializar_demo_pro.py` carga datos de ejemplo marcados "(demo)".
- Variable opcional `FERNETOS_DB` para usar otra base de datos.

### Formulador Pro
- Catálogo de familias en `config/familias_pro.yaml` (rangos de ABV,
  azúcar, % de vino, pH, turbidez, reposo mínimo, perfil sensorial
  objetivo de 14 atributos, tolerancias, modos de servicio, rúbricas).
- **Solver de balance de masas con contracción real alcohol-agua**:
  calcula alcohol base, agua y azúcar (seca o jarabe a °Bx dado) para
  dar exactamente el ABV, los g/L y el volumen pedidos, contando el
  alcohol y el azúcar que ya traen tinturas y vino. Masa de cada
  componente para pesar en balanza.
- Perfil sensorial predicho (modelo transparente: priores por grupo
  funcional, ley de Stevens, supresión de amargor por azúcar).
- **Optimizador** de dosis hacia un perfil objetivo, con límites por
  ingrediente, stock disponible, peso del costo, dosis fijas y azúcar
  opcional.
- Mapa de sensibilidad (qué atributo mueve cada ingrediente).
- **Versionado de recetas** con estados, genealogía, comparación entre
  versiones y ficha técnica PDF.
- Costos por litro y por botella, calculadora de margen.
- Calculadoras: dilución con contracción, jarabes, densidad → azúcar o
  ABV, lectura de alcohómetro en licor dulce (obscuración).
- **Calibración del modelo con tus catas** (mínimos cuadrados no
  negativos con regularización hacia los priores).

### Producción y calidad
- Lotes trazables desde una versión, plan vs. real (lo pesado), ABV y
  azúcar esperados con las cantidades reales, descuento de stock de
  tinturas, eventos de trazabilidad.
- Mediciones de laboratorio (ABV, densidad, °Bx, pH, turbidez, color,
  prueba de frío, volumen) y **QC con semáforo** contra la especificación.
- Cálculo de **corrección de lote** (alcohol, agua y azúcar mínimos).
- Carta de control de ABV entre lotes y ficha de lote PDF.

### Laboratorio sensorial
- Sesiones a ciegas: descriptiva, triangular, dúo-trío, preferencia y
  **simulacro de jurado** con rúbrica; códigos ciegos y hoja de servicio
  con orden balanceado.
- Estadística: binomial exacta e IC de discriminadores, cálculo de
  tamaño de panel, ANOVA muestra + catador, Tukey, desempeño de
  catadores (repetibilidad, discriminación, concordancia, sesgo).
- Perfiles de referencia propios.

### Preparación para competencia
- Postulaciones con fecha límite, lote, rúbrica y ABV declarado.
- Checklist automático (QC, ABV declarado vs. medido, reposo a la
  fecha límite, consistencia entre lotes, validación con panel, puntaje)
  más tareas manuales.
- Puntaje estimado y probabilidad de medalla según el tamaño del jurado.
- **Micro-ajuste guiado por la cata** → nueva versión hija en un clic.
- Dossier PDF.

### Correcciones y mantenimiento
- Archivos renombrados a ASCII (`documentacion.py`,
  `fernetos-diseno-y-roadmap.md`): los nombres con emoji/acentos
  llegaban rotos al comprimir.
- 29 tests nuevos (`tests/test_pro.py`); toda la suite anterior sigue pasando.
