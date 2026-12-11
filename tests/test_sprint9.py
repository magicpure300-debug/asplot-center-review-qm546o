# -*- coding: utf-8 -*-
"""
Pruebas Sprint 9: correcciones de calidad (materiales, nombres, planos,
solicitud con plano, reportes con membrete y eliminaciones logicas).
"""
import os
import shutil
import sys
import tempfile
from datetime import datetime
from io import BytesIO

from fpdf import FPDF

ORIGEN = os.environ.get(
    'ASPLOT_ORIGEN', r'C:\Users\L\Desktop\Programa Asplot\Programa Asplot')
DESTINO = os.path.join(tempfile.gettempdir(), 'asplot_sprint9_test')

IGNORAR = shutil.ignore_patterns(
    'venv', '.venv', '__pycache__', 'instance', '*.pyc', 'migracion',
    '.git', '.harness-memory', '.opencode', 'specs'
)

if os.path.exists(DESTINO):
    shutil.rmtree(DESTINO)
shutil.copytree(ORIGEN, DESTINO, ignore=IGNORAR)
os.makedirs(os.path.join(DESTINO, 'instance'), exist_ok=True)
os.chdir(DESTINO)
sys.path.insert(0, DESTINO)

from app import create_app                                   # noqa: E402
from models import (db, Usuario, Cliente, Proyecto, TipoPlano,  # noqa: E402
                    Plano, Material, Inventario)
import validacion_texto as textos                            # noqa: E402

app = create_app()
app.config['TESTING'] = True
FALLOS = []


def check(nombre, cond, detalle=''):
    if cond:
        print('OK   ', nombre)
    else:
        FALLOS.append(nombre)
        print('FALLO', nombre, detalle)


def pdf_bytes(texto='Plano de prueba'):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font('Helvetica', '', 12)
    pdf.cell(0, 10, texto)
    salida = BytesIO()
    pdf.output(salida)
    return salida.getvalue()


def guardar_pdf(nombre):
    carpeta = os.path.join(DESTINO, 'static', 'uploads', 'planos')
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, nombre)
    with open(ruta, 'wb') as archivo:
        archivo.write(pdf_bytes())
    return ruta


with app.app_context():
    admin = Usuario.query.filter_by(email='admin@asplot.com').first()
    admin.set_password('admin123')
    tipo = TipoPlano.query.first()
    if tipo is None:
        tipo = TipoPlano(nombre_tipo='Arquitectonico')
        db.session.add(tipo)
        db.session.flush()
    db.session.commit()

_ctx = app.app_context()
_ctx.push()
admin = Usuario.query.filter_by(email='admin@asplot.com').first()
tipo = TipoPlano.query.first()

admin_cli = app.test_client()
admin_cli.post('/login', data={'email': 'admin@asplot.com',
                               'password': 'admin123'})
publico = app.test_client()

# ---------------------------------------------------------------------------
# 1. Nombres y apellidos
# ---------------------------------------------------------------------------
ok, limpio, error = textos.validar_nombre('  Ana   María  ', 'El nombre')
check('N1. acepta acentos y normaliza espacios',
      ok and limpio == 'Ana María', error)
ok, _, error = textos.validar_nombre('Pérez-Gómez', 'El apellido')
check('N2. acepta guion y apostrofo', ok,
      error)
ok, _, error = textos.validar_nombre('123', 'El apellido')
check('N3. rechaza solo numeros', not ok)
ok, _, error = textos.validar_nombre('Perez2', 'El apellido')
check('N4. rechaza numeros mezclados', not ok)
ok, _, error = textos.validar_nombre('A', 'El nombre')
check('N5. rechaza una sola letra', not ok)

# ---------------------------------------------------------------------------
# 2. Clientes: validacion y eliminacion logica
# ---------------------------------------------------------------------------
r = admin_cli.post('/clientes/crear', data={
    'nombre': 'Carlos', 'apellido': '123', 'email': 'malo.nombre@test.com',
    'telefono': '04141234567', 'direccion': 'Maturin'},
    follow_redirects=True)
check('C1. cliente con apellido numerico no se crea',
      Cliente.query.filter_by(email='malo.nombre@test.com').first() is None)
check('C2. muestra el motivo (solo letras)',
      'solo puede contener letras' in r.get_data(as_text=True))

r = admin_cli.post('/clientes/crear', data={
    'nombre': 'José', 'apellido': 'Pérez', 'email': 'jose@test.com',
    'telefono': '04141234567', 'direccion': 'Maturin'},
    follow_redirects=True)
cliente = Cliente.query.filter_by(email='jose@test.com').first()
check('C3. cliente valido con acentos se crea', cliente is not None)
check('C4. cliente nuevo queda activo', cliente and cliente.activo)

admin_cli.get('/clientes/eliminar/%d' % cliente.id_cliente,
              follow_redirects=True)
db.session.refresh(cliente)
check('C5. eliminar cliente es logico (activo=False)',
      cliente.activo is False)
check('C6. el cliente desactivado no aparece en el listado',
      'jose@test.com' not in admin_cli.get('/clientes').get_data(as_text=True))

# ---------------------------------------------------------------------------
# 3. Materiales: crear con precios, editar y desactivar
# ---------------------------------------------------------------------------
r = admin_cli.post('/inventario/materiales/crear', data={
    'nombre_material': 'Papel prueba A3', 'descripcion': 'Demo',
    'categoria': 'papel', 'subcategoria': 'A3',
    'precio_unitario': '9.50', 'precio_compra': '4.25',
    'unidad_medida': 'rollo', 'stock_minimo': '5',
    'cantidad_inicial': '7', 'ubicacion': 'Estante A'},
    follow_redirects=True)
material = Material.query.filter_by(nombre_material='Papel prueba A3').first()
check('M1. material creado', material is not None)
check('M2. guarda precio de venta', material and float(
    material.precio_unitario) == 9.50, material and material.precio_unitario)
check('M3. guarda precio de compra', material and float(
    material.precio_compra) == 4.25)
check('M4. crea inventario inicial', Inventario.query.filter_by(
    id_material=material.id_material, cantidad=7).first() is not None)

r = admin_cli.get('/inventario/materiales/editar/%d' % material.id_material)
html = r.get_data(as_text=True)
check('M5. formulario de edicion carga (ya no esta vacio)',
      r.status_code == 200 and 'Editar Material' in html
      and 'value="9.50"' in html, r.status_code)

r = admin_cli.post('/inventario/materiales/editar/%d' % material.id_material,
                   data={'nombre_material': 'Papel prueba A3',
                         'descripcion': 'Editado', 'categoria': 'papel',
                         'subcategoria': 'A3', 'precio_unitario': '11.00',
                         'precio_compra': '5.50', 'unidad_medida': 'rollo',
                         'stock_minimo': '6'}, follow_redirects=True)
db.session.refresh(material)
check('M6. editar material guarda los cambios',
      float(material.precio_unitario) == 11.00 and material.descripcion == 'Editado')

admin_cli.get('/inventario/materiales/eliminar/%d' % material.id_material,
              follow_redirects=True)
db.session.refresh(material)
check('M7. eliminar material es logico (activo=False)',
      material.activo is False)
check('M8. el material desactivado no aparece en el listado',
      'Papel prueba A3' not in admin_cli.get('/inventario/materiales').get_data(as_text=True))

# ---------------------------------------------------------------------------
# 4. Solicitud publica: plano obligatorio
# ---------------------------------------------------------------------------
datos = {'nombre': 'Solicitante', 'apellido': 'Prueba',
         'email': 'solicitud9@test.com', 'telefono': '04141234567',
         'direccion': 'Maturin', 'tipo_servicio': 'plano',
         'nombre_proyecto': 'Proyecto sin plano', 'descripcion': 'Prueba'}

r = publico.post('/solicitud', data=datos)
html = r.get_data(as_text=True)
check('S1. solicitud sin plano responde 400', r.status_code == 400,
      r.status_code)
check('S2. explica que el plano es obligatorio',
      'Adjunte el plano' in html)
check('S3. no crea el proyecto',
      Proyecto.query.filter_by(nombre_proyecto='Proyecto sin plano').first()
      is None)

datos['archivo_solicitud'] = (BytesIO(pdf_bytes()), 'plano.pdf')
r = publico.post('/solicitud', data=datos,
                 content_type='multipart/form-data')
proyecto = Proyecto.query.filter_by(nombre_proyecto='Proyecto sin plano').first()
check('S4. solicitud con plano se crea', proyecto is not None,
      r.status_code)
check('S5. guarda el nombre del archivo en el proyecto',
      proyecto and proyecto.archivo_solicitud)
check('S6. el archivo existe en uploads',
      proyecto and os.path.isfile(os.path.join(
          DESTINO, 'static', 'uploads', 'planos', 'solicitudes',
          proyecto.archivo_solicitud)))

# ---------------------------------------------------------------------------
# 5. Cotizacion: subir el plano desde el formulario
# ---------------------------------------------------------------------------
with app.app_context():
    cliente = Cliente(nombre='Cliente', apellido='Cotiza',
                      email='cotiza@test.com', telefono='04141234567',
                      direccion='Maturin')
    db.session.add(cliente)
    db.session.flush()
    sin_plano = Proyecto(id_cliente=cliente.id_cliente,
                         nombre_proyecto='Proyecto sin adjunto',
                         descripcion='Prueba', tipo_servicio='plano',
                         estado='solicitado')
    db.session.add(sin_plano)
    db.session.commit()
    id_sin_plano = sin_plano.id_proyecto

html = admin_cli.get('/proyectos/%d/aprobar' % id_sin_plano).get_data(
    as_text=True)
check('P1. el formulario ofrece subir el plano',
      'name="archivo_plano"' in html)
check('P2. avisa que el proyecto no tiene plano',
      'no tiene ningún plano adjunto' in html)

r = admin_cli.post('/proyectos/%d/aprobar' % id_sin_plano,
                   data={'presupuesto': '25', 'notas': 'Prueba',
                         'archivo_plano': (BytesIO(pdf_bytes()), 'nuevo.pdf')},
                   content_type='multipart/form-data',
                   follow_redirects=True)
proyecto = Proyecto.query.get(id_sin_plano)
check('P3. la cotizacion guarda el plano adjunto',
      proyecto.archivo_solicitud is not None, proyecto.archivo_solicitud)
check('P4. el proyecto queda cotizado', proyecto.estado == 'cotizado')
check('P5. el archivo del plano existe',
      proyecto.archivo_solicitud and os.path.isfile(os.path.join(
          DESTINO, 'static', 'uploads', 'planos',
          proyecto.archivo_solicitud)))

# ---------------------------------------------------------------------------
# 6. Planos: ver, descargar y eliminar logico
# ---------------------------------------------------------------------------
with app.app_context():
    proyecto = Proyecto.query.filter_by(nombre_proyecto='Proyecto sin adjunto').first()
    nombre_archivo = 'plano_ver.pdf'
    guardar_pdf(nombre_archivo)
    plano = Plano(id_proyecto=proyecto.id_proyecto,
                  id_tipo_plano=tipo.id_tipo_plano,
                  id_usuario=admin.id_usuario,
                  nombre_plano='Plano visible',
                  archivo=nombre_archivo)
    db.session.add(plano)
    db.session.commit()
    id_plano = plano.id_plano

r = admin_cli.get('/planos/ver/%d' % id_plano)
check('L1. ver plano devuelve el PDF',
      r.status_code == 200 and r.data.startswith(b'%PDF'), r.status_code)
r = admin_cli.get('/planos/descargar/%d' % id_plano)
check('L2. descargar plano devuelve el PDF',
      r.status_code == 200 and r.data.startswith(b'%PDF'), r.status_code)
r = admin_cli.get('/planos/detalle/%d' % id_plano)
check('L3. detalle del plano carga la calidad',
      r.status_code == 200 and 'Calidad del archivo' in r.get_data(as_text=True),
      r.status_code)

r = admin_cli.get('/planos/editar/%d' % id_plano)
check('L4. formulario de edicion del plano carga',
      r.status_code == 200 and 'Editar Plano' in r.get_data(as_text=True),
      r.status_code)
admin_cli.post('/planos/editar/%d' % id_plano,
               data={'nombre_plano': 'Plano renombrado',
                     'id_tipo_plano': tipo.id_tipo_plano},
               follow_redirects=True)
plano = Plano.query.get(id_plano)
check('L5. editar plano guarda el nuevo nombre',
      plano.nombre_plano == 'Plano renombrado', plano.nombre_plano)

admin_cli.get('/planos/eliminar/%d' % id_plano, follow_redirects=True)
plano = Plano.query.get(id_plano)
check('L6. eliminar plano es logico (activo=False)',
      plano is not None and plano.activo is False)
check('L7. el archivo del plano se conserva',
      os.path.isfile(os.path.join(DESTINO, 'static', 'uploads', 'planos',
                                  nombre_archivo)))
check('L8. el plano desactivado no aparece en el listado',
      'Plano renombrado' not in admin_cli.get('/planos').get_data(as_text=True))

# ---------------------------------------------------------------------------
# 7. Reportes con membrete
# ---------------------------------------------------------------------------
r = admin_cli.post('/reportes/generar',
                   data={'tipo_reporte': 'clientes', 'periodo': 'mes'})
check('R1. reporte de clientes responde PDF',
      r.status_code == 200 and r.data.startswith(b'%PDF'), r.status_code)
try:
    from pypdf import PdfReader
    texto = PdfReader(BytesIO(r.data)).pages[0].extract_text()
except Exception as error:
    texto = ''
    print('aviso pypdf:', error)
check('R2. el PDF lleva el membrete ASPLOT CENTER',
      'ASPLOT CENTER' in texto, texto[:80])
check('R3. incluye el titulo del reporte', 'Reporte de Clientes' in texto)

r = admin_cli.post('/reportes/generar',
                   data={'tipo_reporte': 'proyectos', 'periodo': 'mes'})
try:
    texto = PdfReader(BytesIO(r.data)).pages[0].extract_text()
except Exception:
    texto = ''
check('R4. reporte de proyectos responde PDF',
      r.status_code == 200 and r.data.startswith(b'%PDF'))
check('R5. el reporte de proyectos incluye proyecto y cliente',
      'Proyecto sin adjunto' in texto and 'Cotiza' in texto, texto[:120])

# ---------------------------------------------------------------------------
# 8. Copilot: el SQL queda como detalle tecnico
# ---------------------------------------------------------------------------
r = admin_cli.get('/copilot')
check('K1. la pagina ya no dice «Ver SQL ejecutado»',
      'Ver SQL ejecutado' not in r.get_data(as_text=True))
r = admin_cli.post('/copilot', data={'pregunta': 'facturacion del mes'})
html = r.get_data(as_text=True)
check('K2. tras consultar aparece el detalle tecnico',
      'Detalle técnico' in html and 'copilot-sql-pie' in html)
check('K3. la tabla de resultados sigue visible', 'copilot-tabla' in html)

# ---------------------------------------------------------------------------
# 9. Proyectos: eliminacion logica (estado rechazado)
# ---------------------------------------------------------------------------
with app.app_context():
    cliente_proy = Cliente(nombre='Cliente', apellido='Proyecto',
                           email='proyecto9@test.com', telefono='04141234567',
                           direccion='Maturin')
    db.session.add(cliente_proy)
    db.session.flush()
    proyecto_borrar = Proyecto(id_cliente=cliente_proy.id_cliente,
                               nombre_proyecto='Proyecto a eliminar',
                               descripcion='Prueba', tipo_servicio='plano',
                               estado='solicitado')
    db.session.add(proyecto_borrar)
    db.session.commit()
    id_borrar = proyecto_borrar.id_proyecto

proyecto_borrar = Proyecto.query.get(id_borrar)
r = admin_cli.post('/proyectos/%d/eliminar' % id_borrar,
                   follow_redirects=True)
db.session.refresh(proyecto_borrar)
check('PR1. eliminar proyecto lo deja en rechazado',
      proyecto_borrar.estado == 'rechazado', proyecto_borrar.estado)
check('PR2. el proyecto sigue existiendo (no se borra la fila)',
      Proyecto.query.get(id_borrar) is not None)
check('PR3. la nota registra la eliminacion',
      'Eliminado' in (proyecto_borrar.notas or ''))
check('PR4. no aparece en la lista de solicitados',
      'Proyecto a eliminar' not in admin_cli.get('/proyectos').get_data(
          as_text=True))
check('PR5. el detalle sigue accesible',
      admin_cli.get('/proyectos/%d' % id_borrar).status_code == 200)

# ---------------------------------------------------------------------------
print()
if FALLOS:
    print('RESULTADO: %d FALLOS' % len(FALLOS))
    for fallo in FALLOS:
        print(' -', fallo)
    sys.exit(1)
print('RESULTADO: TODAS LAS PRUEBAS EN VERDE')
