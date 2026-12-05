# -*- coding: utf-8 -*-
"""
Genera el anexo de evidencias de IA en Word (Arial 13, A4, encabezado con
los datos del autor). Se puede regenerar cuando cambie docs/ANEXO_IA.md.
"""
import os

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

SALIDA = r'C:\Users\L\Downloads\ANEXO_IA_ASPLOT.docx'
AUTOR = 'Hector Lisandro Mayaudón Ramos'
CEDULA = 'C.I. 28.474.173'

doc = Document()

# ---------------------------------------------------------------------------
# Estilo base: Arial 13, A4, márgenes de 2,5 cm
# ---------------------------------------------------------------------------
seccion = doc.sections[0]
seccion.page_width = Cm(21)
seccion.page_height = Cm(29.7)
for lado in ('top_margin', 'bottom_margin', 'left_margin', 'right_margin'):
    setattr(seccion, lado, Cm(2.5))

normal = doc.styles['Normal']
normal.font.name = 'Arial'
normal.font.size = Pt(13)
normal.element.rPr.rFonts.set(qn('w:eastAsia'), 'Arial')
normal.paragraph_format.space_after = Pt(6)
normal.paragraph_format.line_spacing = 1.15


def fuente(corrida, tamano=13, negrita=False, color=None):
    corrida.font.name = 'Arial'
    corrida.font.size = Pt(tamano)
    corrida.font.bold = negrita
    if color:
        corrida.font.color.rgb = color


def parrafo(texto, tamano=13, negrita=False, alineacion=None, espacio=6):
    p = doc.add_paragraph()
    if alineacion is not None:
        p.alignment = alineacion
    p.paragraph_format.space_after = Pt(espacio)
    fuente(p.add_run(texto), tamano, negrita)
    return p


def titulo(texto, tamano=16):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(6)
    fuente(p.add_run(texto), tamano, True, RGBColor(0x1D, 0x4E, 0xD8))
    return p


def vineta(texto, tamano=13):
    p = doc.add_paragraph(style='List Bullet')
    p.paragraph_format.space_after = Pt(3)
    fuente(p.add_run(texto), tamano)
    return p


def tabla(encabezados, filas, anchos=None, tamano=10):
    t = doc.add_table(rows=1, cols=len(encabezados))
    t.style = 'Table Grid'
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, texto in enumerate(encabezados):
        celda = t.rows[0].cells[i]
        celda.text = ''
        fuente(celda.paragraphs[0].add_run(texto), tamano, True)
    for fila in filas:
        celdas = t.add_row().cells
        for i, texto in enumerate(fila):
            celdas[i].text = ''
            fuente(celdas[i].paragraphs[0].add_run(texto), tamano)
    if anchos:
        for fila in t.rows:
            for i, ancho in enumerate(anchos):
                fila.cells[i].width = Cm(ancho)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


# ---------------------------------------------------------------------------
# Encabezado y pie
# ---------------------------------------------------------------------------
encabezado = seccion.header.paragraphs[0]
encabezado.text = ''
fuente(encabezado.add_run(AUTOR), 9, True)
fuente(encabezado.add_run('   ·   ' + CEDULA +
                          '   ·   ASPLOT CENTER'), 9)
encabezado.alignment = WD_ALIGN_PARAGRAPH.LEFT

pie = seccion.footer.paragraphs[0]
pie.text = ''
pie.alignment = WD_ALIGN_PARAGRAPH.CENTER
fuente(pie.add_run('Anexo de evidencias — IA en ASPLOT CENTER'), 8)

# ---------------------------------------------------------------------------
# Portada corta
# ---------------------------------------------------------------------------
parrafo('ASPLOT CENTER', 20, True, WD_ALIGN_PARAGRAPH.CENTER, 2)
parrafo('Anexo de evidencias: observaciones del ERS y estado de la IA',
        15, True, WD_ALIGN_PARAGRAPH.CENTER, 18)
parrafo('Documento de apoyo para la defensa del proyecto. Responde punto por '
        'punto a las observaciones de revisión del ERS y documenta el estado '
        'de los cuatro agentes de IA implementados.', 12, False,
        WD_ALIGN_PARAGRAPH.JUSTIFY, 12)
parrafo('%s — %s' % (AUTOR, CEDULA), 11, False, WD_ALIGN_PARAGRAPH.RIGHT, 2)

# ---------------------------------------------------------------------------
# Parte A
# ---------------------------------------------------------------------------
titulo('Parte A. Correcciones de concepto en el ERS')

parrafo('A.1. DBMS frente a ORM', 13, True)
tabla(
    ['Observación', 'Respuesta', 'Evidencia'],
    [['«La base de datos… será SQLAlchemy» debe redactarse como MySQL 8.0 '
      '(DBMS) + SQLAlchemy (ORM)',
      'Corregido. MySQL 8.0 es el Sistema Gestor de Base de Datos; SQLAlchemy '
      'es el ORM de la capa de persistencia en Python/Flask; PyMySQL es el '
      'driver.',
      'config.py (mysql+pymysql://…), docs/MIGRACION_MYSQL.md, '
      'requirements.txt']],
    anchos=[5.0, 7.0, 4.0])

parrafo('Redacción recomendada para el ERS:', 13, True, espacio=2)
parrafo('«La persistencia se implementa sobre el Sistema Gestor de Base de '
        'Datos MySQL 8.0; el acceso a datos desde Flask se realiza mediante '
        'el ORM SQLAlchemy (driver PyMySQL), con SQLite como motor de respaldo '
        'para desarrollo y demostración.»', 12, False,
        WD_ALIGN_PARAGRAPH.JUSTIFY, 10)

parrafo('A.2. Almacenamiento de planos (.DWG / .PDF)', 13, True)
tabla(
    ['Observación', 'Respuesta', 'Evidencia'],
    [['En MySQL solo metadatos y rutas; los binarios en el sistema de '
      'archivos (o S3/blob)',
      'Implementado así. La tabla planos guarda el nombre relativo del '
      'archivo; los PDF/DXF/DWG viven en static/uploads/planos y los adjuntos '
      'de solicitudes en …/solicitudes. Ningún binario se almacena en la base.',
      'models.py (Plano.archivo), app.py (subida y UPLOAD_FOLDER), config.py']],
    anchos=[5.0, 7.0, 4.0])

parrafo('Redacción recomendada para el ERS:', 13, True, espacio=2)
parrafo('«En MySQL se almacenan únicamente los metadatos del plano y la ruta '
        'relativa del archivo; los archivos binarios residen en el sistema de '
        'archivos del servidor (con posibilidad de migrar a un bucket '
        'S3/blob sin cambiar el esquema), evitando degradar el rendimiento del '
        'motor SQL.»', 12, False, WD_ALIGN_PARAGRAPH.JUSTIFY, 6)

# ---------------------------------------------------------------------------
# Parte B
# ---------------------------------------------------------------------------
doc.add_page_break()
titulo('Parte B. Los cuatro agentes de IA')

parrafo('La plataforma se diseñó con una arquitectura aditiva: cada agente '
        'es un módulo o ruta nueva sobre las tablas existentes, sin '
        'migraciones ni reingeniería, y con el humano siempre decidiendo. '
        'Donde el ERS propone LLM, visión o ML, se entregó primero una v1 '
        'determinista y operativa (funciona sin API, sin GPU y sin internet); '
        'la v2 avanzada queda diferida en el backlog.', 12, False,
        WD_ALIGN_PARAGRAPH.JUSTIFY, 10)

agentes = [
    ('B.1. Cubicación y cotización automática (CU10, CU14)',
     'LLM + RAG que analice PDF/DXF/DWG, extraiga dimensiones, calcule área, '
     'consumo e insumos y cotice sin intervención humana.',
     'Análisis de PDF (pypdf) y DXF (lector propio de $EXTMIN/$EXTMAX), '
     'cálculo de área en m², insumos proporcionales, tarifa + margen y '
     'propuesta de precio en el formulario de cotización. El humano confirma.',
     'LLM/RAG para planos no normalizados y soporte de DWG (formato '
     'propietario).',
     'cotizador_auto.py, POST /proyectos/<id>/cotizacion-automatica, botón '
     '«Calcular automáticamente», docs/SPRINT_5.md, specs/005, '
     'tests/test_sprint5.py'),
    ('B.2. Control de calidad visual (CU13, CU20)',
     'Visión por computador (OpenCV/YOLO) para detectar líneas superpuestas, '
     'tramado deficiente, texto fuera de margen y escalas no estándar.',
     'Checklist de calidad: formato declarado vs. real (firmas de bytes), DPI '
     'en JPG/PNG sin Pillow, tamaño de página A0–A4 en PDF y detección de '
     'archivos corruptos. Avisa sin bloquear la subida.',
     'Visión por computador real (OpenCV/YOLO): requiere un dataset de '
     'defectos anotado y ciclo de entrenamiento/validación.',
     'calidad_planos.py, checklist en detalle_plano.html, avisos al subir, '
     'docs/SPRINT_6.md, specs/006, tests/test_sprint6.py'),
    ('B.3. Inventario predictivo y cadena de suministro (CU19, CU21)',
     'Análisis de series temporales del consumo de papel, bobinas y tintas; '
     'alertas predictivas y órdenes de compra óptimas.',
     'Velocidad de consumo desde facturas (ventana de 90 días), ajuste por '
     'proyectos activos, punto de reorden, días restantes, compra sugerida y '
     'silencio persistente de alertas. Panel en /inventario.',
     'Modelo de series temporales, EOQ completo e integración con proveedores.',
     'inventario_predictivo.py, panel en /inventario, '
     'instance/inventario_alertas.json, docs/SPRINT_6.md, specs/006, '
     'tests/test_sprint6.py'),
    ('B.4. Copilot administrativo y reportes en lenguaje natural '
     '(CU29, CU37, CU38)',
     'Agente conversacional que traduzca preguntas de la directiva a SQL '
     'optimizado sobre MySQL y devuelva el análisis al instante.',
     'Página /copilot (solo admin): 8 plantillas deterministas sin API + '
     'proveedor OpenAI-compatible opcional; validador de SQL de solo lectura '
     'con catálogo cerrado de tablas; interpretación, SQL y tabla; auditoría '
     'en el log.',
     'Historial de conversaciones persistente, gráficos y generación de PDF '
     'desde el copilot.',
     'copilot.py, GET/POST /copilot, templates/copilot.html, '
     'docs/SPRINT_7.md, specs/008, tests/test_sprint7.py'),
]

for titulo_agente, observacion, hecho, pendiente, evidencia in agentes:
    parrafo(titulo_agente, 13, True)
    tabla(['Aspecto', 'Detalle'],
          [['Observación del ERS', observacion],
           ['Hecho (v1)', hecho],
           ['Pendiente (v2)', pendiente],
           ['Evidencia', evidencia]],
          anchos=[3.8, 12.2], tamano=10)

# ---------------------------------------------------------------------------
# Parte C
# ---------------------------------------------------------------------------
doc.add_page_break()
titulo('Parte C. Cobertura de los agentes')

tabla(['Agente', 'Historia', 'v1 determinista', 'Desplegado', 'v2 avanzada'],
      [['Cubicación y cotización', 'PB-10', 'Sprint 5', 'Sí',
        'LLM/RAG + DWG'],
       ['Calidad visual', 'PB-13', 'Sprint 6', 'Sí', 'OpenCV/YOLO'],
       ['Inventario predictivo', 'PB-11', 'Sprint 6', 'Sí',
        'Series temporales / EOQ'],
       ['Copilot NL→SQL', 'PB-12', 'Sprint 7', 'Sí', 'Historial/gráficos']],
      anchos=[4.2, 2.2, 3.2, 2.4, 4.0], tamano=10)

parrafo('Cobertura: 4 de 4 agentes con v1 funcional; 0 de 4 requieren un '
        'proveedor de IA para operar (el LLM es opcional en PB-12 y la '
        'visión/ML queda como v2 explícita). Sin cambios de esquema en '
        'ninguna historia.', 12, False, WD_ALIGN_PARAGRAPH.JUSTIFY, 10)

# ---------------------------------------------------------------------------
# Parte D
# ---------------------------------------------------------------------------
titulo('Parte D. Reglas de diseño de la capa de IA')

for texto in [
    'Sin reingeniería: los agentes son módulos o rutas nuevas sobre las '
    'tablas existentes; no se modifica el esquema.',
    'Determinismo primero: todo funciona sin servicios externos; el LLM es '
    'una capa opcional detrás de variables de entorno.',
    'Seguridad: SQL de solo lectura, catálogo cerrado de tablas, LIMIT y '
    'auditoría; claves solo en el entorno (.env.example sin valores).',
    'Humano en el bucle: el sistema sugiere (precio, compra, alertas); la '
    'persona decide. Ningún agente escribe datos por sí solo.',
    'Portabilidad: Python puro + urllib; funciona en Windows, Render y el '
    'servidor casero (Termux/Android) sin dependencias nativas pesadas.',
]:
    vineta(texto, 12)

parrafo('Nota de alcance: el demo oficial se ejecuta en un servidor casero '
        '(Termux/Android) con nginx y gunicorn; la misma base de código '
        'opera sobre MySQL 8 en producción.', 10, False,
        WD_ALIGN_PARAGRAPH.JUSTIFY, 0)

doc.save(SALIDA)
print('generado:', SALIDA)
