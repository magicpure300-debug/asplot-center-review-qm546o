from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file, jsonify
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.utils import secure_filename
from models import db, Usuario, Cliente, Proyecto, TipoPlano, Plano, Material, Inventario, Factura, DetalleFactura
from sqlalchemy.orm import selectinload, joinedload  # Sprint 2 - PB-04 (evitar N+1)
from config import config
import os
import re
import threading
import time
from datetime import datetime, date, timedelta
from fpdf import FPDF
from cachear import cache, cachear_ruta  # Sprint 3 - PB-06
import cotizador_auto  # Sprint 5 - PB-10 (cubicacion y cotizacion automatica)
import inventario_predictivo  # Sprint 6 - PB-11 (prediccion de reabastecimiento)
import calidad_planos  # Sprint 6 - PB-13 (calidad de planos)
import copilot as copilot_modulo  # Sprint 7 - PB-12 (copilot NL -> SQL)
import validacion_telefono as telefonos  # Sprint 8 - validacion de lineas
import validacion_texto as textos  # Sprint 9 - nombres y apellidos
import io
import gzip
import json
import urllib.request
from io import BytesIO


# =============================================================================
# Sprint 3 (PB-07) - Compresión gzip para respuestas de texto
# Middleware WSGI ligero: comprime HTML/CSS/JS/JSON/XML cuando el navegador
# lo acepta (Accept-Encoding: gzip) y el cuerpo supera el umbral mínimo.
# Reduce drásticamente el peso de plantillas y estáticos sin dependencias.
# =============================================================================
UMBRAL_GZIP = 512  # bytes mínimos para compensar la CPU de comprimir
TIPOS_TEXTO = ('text/html', 'text/css', 'application/javascript',
               'text/javascript', 'application/json', 'text/xml',
               'image/svg+xml', 'text/plain')


class CompresionGzip:
    """Middleware WSGI de compresión gzip (solo si el cliente lo soporta)."""

    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        if 'gzip' not in environ.get('HTTP_ACCEPT_ENCODING', ''):
            return self.app(environ, start_response)

        fragmentos = []
        codigo = [200]
        cabeceras = []

        def inicio(status, headers, exc_info=None):
            codigo[0] = int(status.split(' ', 1)[0])
            cabeceras[:] = headers
            return fragmentos.append

        cuerpo = b''.join(self.app(environ, inicio))

        tipo = dict((k.lower(), v) for k, v in cabeceras).get('content-type', '')
        ya_comprimido = any(t in tipo for t in ('gzip', 'zip', 'pdf', 'png', 'jpeg'))
        if (codigo[0] == 200 and len(cuerpo) >= UMBRAL_GZIP
                and tipo.startswith(TIPOS_TEXTO) and not ya_comprimido):
            cuerpo = gzip.compress(cuerpo, compresslevel=6)
            cabeceras = [(k, v) for k, v in cabeceras if k.lower() != 'content-length']
            cabeceras.append(('Content-Encoding', 'gzip'))
            cabeceras.append(('Vary', 'Accept-Encoding'))

        start_response(f'{codigo[0]} OK', cabeceras)
        return [cuerpo]


def _notificar_telegram(texto):
    """Aviso opcional por Telegram (G60). Falla en silencio: nunca bloquea
    ni rompe una solicitud pública si el bot no está configurado o sin red."""
    token = os.environ.get('ASPLOT_TELEGRAM_TOKEN')
    chat = os.environ.get('ASPLOT_TELEGRAM_CHAT')
    if not token or not chat:
        return False
    try:
        datos = json.dumps({'chat_id': int(chat), 'text': texto}).encode('utf-8')
        peticion = urllib.request.Request(
            f'https://api.telegram.org/bot{token}/sendMessage',
            data=datos,
            headers={'Content-Type': 'application/json'}
        )
        urllib.request.urlopen(peticion, timeout=6)
        print('aviso telegram enviado', flush=True)
        return True
    except Exception as error:
        print('aviso telegram fallo:', repr(error)[:120], flush=True)
        return False


def create_app():
    """Factory function para crear la aplicación Flask"""
    app = Flask(__name__)
    
    # Configuración (FLASK_CONFIG=development|production|mysql; por defecto development)
    # Con FLASK_CONFIG=mysql la app usa MySQL si MYSQL_HOST/MYSQL_USER/MYSQL_PASSWORD
    # están definidas; sin ellas sigue en SQLite (respaldo).
    app.config.from_object(config[os.environ.get('FLASK_CONFIG', 'development')])
    
    # Inicializar extensiones
    db.init_app(app)

    # =========================================================================
    # SPRINT 7 - Datos de navegacion: migas (breadcrumb) y badges del menu
    # Los conteos son dos COUNT simples; el dashboard ya esta cacheado 60 s.
    # =========================================================================
    MIGAS = {
        'dashboard': ('General', 'Dashboard'),
        'solicitudes': ('Comercial', 'Solicitudes'),
        'clientes': ('Comercial', 'Clientes'),
        'crear_cliente': ('Comercial', 'Nuevo cliente'),
        'editar_cliente': ('Comercial', 'Editar cliente'),
        'detalle_cliente': ('Comercial', 'Ficha de cliente'),
        'proyectos': ('Comercial', 'Proyectos'),
        'crear_proyecto': ('Comercial', 'Nuevo proyecto'),
        'editar_proyecto': ('Comercial', 'Editar proyecto'),
        'detalle_proyecto': ('Comercial', 'Detalle del proyecto'),
        'aprobar_proyecto': ('Comercial', 'Cotizar proyecto'),
        'planos': ('Producción', 'Planos'),
        'subir_plano': ('Producción', 'Subir plano'),
        'detalle_plano': ('Producción', 'Detalle del plano'),
        'buscar_planos': ('Producción', 'Buscar planos'),
        'inventario': ('Producción', 'Inventario'),
        'materiales': ('Producción', 'Materiales'),
        'crear_material': ('Producción', 'Nuevo material'),
        'editar_material': ('Producción', 'Editar material'),
        'ajustar_inventario': ('Producción', 'Ajustar stock'),
        'facturas': ('Facturación', 'Facturas'),
        'crear_factura': ('Facturación', 'Nueva factura'),
        'ver_factura': ('Facturación', 'Factura'),
        'reportes': ('Facturación', 'Reportes'),
        'copilot': ('Administración', 'Copilot'),
        'usuarios': ('Administración', 'Usuarios'),
        'crear_usuario': ('Administración', 'Nuevo usuario'),
        'editar_usuario': ('Administración', 'Editar usuario'),
        'mis_planos': ('Mi cuenta', 'Mis planos'),
    }

    @app.context_processor
    def _datos_navegacion():
        if not current_user.is_authenticated:
            return {'miga': None, 'nav_solicitudes': 0, 'nav_riesgo': 0}
        seccion, titulo = MIGAS.get(request.endpoint or '', ('', ''))
        miga = {'seccion': seccion, 'titulo': titulo} if titulo else None
        nav_solicitudes = 0
        nav_riesgo = 0
        if current_user.es_admin or current_user.es_trabajador:
            nav_solicitudes = Proyecto.query.filter_by(estado='solicitado').count()
            nav_riesgo = (
                db.session.query(db.func.count(Inventario.id_inventario))
                .join(Material)
                .filter(Inventario.cantidad <= Material.stock_minimo)
                .scalar() or 0
            )
        return {'miga': miga, 'nav_solicitudes': nav_solicitudes,
                'nav_riesgo': nav_riesgo}
    
    # =========================================================================
    # Sprint 3 (PB-06) - Invalidación automática de caché tras cada escritura
    # Se engancha al evento after_commit de SQLAlchemy: cualquier INSERT /
    # UPDATE / DELETE invalida las vistas cacheadas que dependen de esos
    # datos (dashboard y reportes), garantizando consistencia sin tener que
    # recordar la invalidación en cada ruta que escribe.
    # =========================================================================
    from sqlalchemy import event
    from sqlalchemy.orm import Session
    
    @event.listens_for(Session, 'after_commit')
    def _invalidar_caché_escrituras(trx):
        cache.invalidar_contiene('dashboard')
        cache.invalidar_contiene('reportes')
        cache.invalidar_contiene('portafolio')
    
    # Configurar Flask-Login
    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = 'login'
    login_manager.login_message = 'Por favor inicia sesión para acceder a esta página.'
    
    @login_manager.user_loader
    def load_user(user_id):
        return Usuario.query.get(int(user_id))
    
    # Crear tablas de la base de datos
    with app.app_context():
        db.create_all()
        # Crear usuario administrador por defecto SOLO en una base nueva.
        # El guard por "no hay ningún usuario" (y no por email concreto) evita
        # que una instalación existente vuelva a sembrar la demo y choque con
        # los emails únicos de clientes/proyectos (caso G60, nov-2026).
        if not Usuario.query.first():
            admin = Usuario(
                nombre_usuario='admin',
                email='admin@asplot.com',
                rol='admin',  # Rol actualizado: 'admin', 'cliente', 'trabajador'
                nombre_completo='Administrador del Sistema',
                activo=True
            )
            # Contraseña configurable por entorno (demo en la nube) con
            # retrocompatibilidad para desarrollo local.
            admin.set_password(os.environ.get('ADMIN_PASSWORD', 'admin123'))
            db.session.add(admin)
            
            # Crear tipos de plano por defecto
            tipos_plano = [
                TipoPlano(nombre_tipo='Arquitectónico', descripcion='Planos arquitectónicos'),
                TipoPlano(nombre_tipo='Estructural', descripcion='Planos estructurales'),
                TipoPlano(nombre_tipo='Eléctrico', descripcion='Planos eléctricos'),
                TipoPlano(nombre_tipo='Plomería', descripcion='Planos de plomería'),
                TipoPlano(nombre_tipo='Mecánico', descripcion='Planos mecánicos'),
                TipoPlano(nombre_tipo='HVAC', descripcion='Planos de climatización'),
                TipoPlano(nombre_tipo='Topográfico', descripcion='Planos topográficos')
            ]
            
            for tipo in tipos_plano:
                db.session.add(tipo)
            
            # Crear cliente y proyecto de ejemplo para poder subir planos
            cliente_ejemplo = Cliente(
                nombre='Cliente',
                apellido='Ejemplo',
                email='ejemplo.sistema@asplot.com',
                telefono='04141234567',
                direccion='Dirección de ejemplo'
            )
            db.session.add(cliente_ejemplo)
            db.session.flush()
            
            proyecto_ejemplo = Proyecto(
                id_cliente=cliente_ejemplo.id_cliente,
                nombre_proyecto='Proyecto de Prueba',
                descripcion='Proyecto de ejemplo para subir planos de prueba',
                tipo_servicio='plano',  # CAMPO OBLIGATORIO
                estado='aprobado'  # Estados válidos: solicitado, cotizado, aprobado, en_progreso, ejecutado, rechazado
            )
            db.session.add(proyecto_ejemplo)
            
            db.session.commit()
        
        # Siembra demo de materiales e inventario (idempotente).
        # En despliegues con BD nueva (p. ej. Render) los módulos de
        # inventario y cotización arrancarían vacíos sin este bloque.
        if not Material.query.first():
            materiales_demo = [
                Material(nombre_material='Papel Bond A0 (rollo 90g)',
                         descripcion='Rollo de papel bond A0 para planos',
                         categoria='papel', subcategoria='A0',
                         precio_unitario=25.00, precio_compra=18.00,
                         unidad_medida='rollo', stock_minimo=5),
                Material(nombre_material='Papel Bond A1 (rollo 90g)',
                         descripcion='Rollo de papel bond A1 para planos',
                         categoria='papel', subcategoria='A1',
                         precio_unitario=18.00, precio_compra=13.00,
                         unidad_medida='rollo', stock_minimo=5),
                Material(nombre_material='Papel Bond A4 (resma 75g)',
                         descripcion='Resma de papel bond A4',
                         categoria='papel', subcategoria='A4',
                         precio_unitario=4.50, precio_compra=3.20,
                         unidad_medida='resma', stock_minimo=10),
                Material(nombre_material='Tinta Negra (cartucho)',
                         descripcion='Cartucho de tinta negra para plotter',
                         categoria='tinta', subcategoria='negro',
                         precio_unitario=60.00, precio_compra=45.00,
                         unidad_medida='cartucho', stock_minimo=3),
                Material(nombre_material='Tinta Color (cartucho)',
                         descripcion='Cartucho de tinta color para plotter',
                         categoria='tinta', subcategoria='color',
                         precio_unitario=85.00, precio_compra=65.00,
                         unidad_medida='cartucho', stock_minimo=3),
                Material(nombre_material='Film Transparente A0',
                         descripcion='Film de protección para planos',
                         categoria='otro',
                         precio_unitario=12.00, precio_compra=8.50,
                         unidad_medida='metro', stock_minimo=8),
            ]
            for material in materiales_demo:
                db.session.add(material)
            db.session.flush()
            # Cantidades: A1 y tinta negra quedan bajo el mínimo para que
            # la demo muestre el estado de "reposición" del inventario.
            existencias = [
                (materiales_demo[0], 12, 'Bodega A'),
                (materiales_demo[1], 4, 'Bodega A'),
                (materiales_demo[2], 30, 'Bodega A'),
                (materiales_demo[3], 2, 'Bodega B'),
                (materiales_demo[4], 6, 'Bodega B'),
                (materiales_demo[5], 20, 'Bodega A'),
            ]
            for material, cantidad, ubicacion in existencias:
                db.session.add(Inventario(
                    id_material=material.id_material,
                    cantidad=cantidad,
                    ubicacion=ubicacion
                ))
            db.session.commit()
    
    # Landing Page (Página de inicio pública)
    @app.route('/')
    def landing():
        return render_template('landing.html')
    
    # =========================================================================
    # Sprint 3 (PB-08) - PORTAFOLIO INTERACTIVO PÚBLICO
    # Muestra los proyectos entregados/en curso (oculta el embudo interno:
    # solicitado, cotizado, rechazado) con filtros por tipo de servicio y
    # rango de presupuesto. Usa los índices del Sprint 2:
    #   ix_proyectos_estado_tipo y ix_proyectos_tipo_servicio.
    # Ruta pública (sin login): material comercial para atraer clientes.
    # =========================================================================
    @app.route('/portafolio')
    @cachear_ruta(ttl=300)  # PB-06: 5 min; se invalida al escribir datos
    def portafolio():
        # Filtros de búsqueda
        tipo_servicio = request.args.get('tipo', '')
        presupuesto_min = request.args.get('presupuesto_min', type=float)
        presupuesto_max = request.args.get('presupuesto_max', type=float)
        
        # Estados visibles al público (el resto es flujo interno de gestión)
        estados_visibles = ('aprobado', 'en_progreso', 'ejecutado')
        
        query = Proyecto.query.options(
            selectinload(Proyecto.cliente),
            selectinload(Proyecto.planos).selectinload(Plano.tipo_plano),
        ).filter(Proyecto.estado.in_(estados_visibles))
        
        if tipo_servicio:
            query = query.filter(Proyecto.tipo_servicio == tipo_servicio)
        if presupuesto_min is not None:
            query = query.filter(Proyecto.presupuesto >= presupuesto_min)
        if presupuesto_max is not None:
            query = query.filter(Proyecto.presupuesto <= presupuesto_max)
        
        proyectos = query.order_by(Proyecto.fecha_solicitud.desc()).all()
        
        # Catálogo de tipos de servicio disponibles (para el filtro)
        tipos_disponibles = [
            valor for (valor,) in db.session.query(Proyecto.tipo_servicio)
            .filter(Proyecto.estado.in_(estados_visibles))
            .distinct().all()
        ]
        
        return render_template('portafolio.html',
                             proyectos=proyectos,
                             tipos_disponibles=tipos_disponibles,
                             tipo_servicio=tipo_servicio,
                             presupuesto_min=presupuesto_min or '',
                             presupuesto_max=presupuesto_max or '')
    
    # Rutas de autenticación
    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if request.method == 'POST':
            email = request.form['email']
            password = request.form['password']
            user = Usuario.query.filter_by(email=email).first()
            
            if user and user.check_password(password):
                login_user(user)
                return redirect(url_for('dashboard'))
            else:
                flash('Credenciales inválidas', 'error')
        
        return render_template('login.html')
    
    @app.route('/registro', methods=['GET', 'POST'])
    def registro():
        if request.method == 'POST':
            nombre = request.form['nombre']
            apellido = request.form['apellido']
            nombre_ok, nombre, nombre_error = textos.validar_nombre(
                nombre, 'El nombre')
            apellido_ok, apellido, apellido_error = textos.validar_nombre(
                apellido, 'El apellido')
            if not (nombre_ok and apellido_ok):
                flash(nombre_error or apellido_error, 'error')
                return redirect(url_for('registro'))
            email = request.form['email']
            telefono = request.form['telefono']
            telefono_ok, telefono, telefono_error = telefonos.validar_telefono(
                telefono)
            if not telefono_ok:
                flash('Teléfono inválido: %s' % telefono_error, 'error')
                return redirect(url_for('registro'))
            direccion = request.form.get('direccion', '')
            password = request.form['password']
            password_confirm = request.form['password_confirm']
            
            # Validaciones
            if password != password_confirm:
                flash('Las contraseñas no coinciden', 'error')
                return redirect(url_for('registro'))
            
            if Usuario.query.filter_by(email=email).first():
                flash('Este correo ya está registrado', 'error')
                return redirect(url_for('registro'))
            
            # Crear usuario con rol cliente
            nombre_usuario = email.split('@')[0]  # Generar nombre de usuario del email
            if Usuario.query.filter_by(nombre_usuario=nombre_usuario).first():
                nombre_usuario = f"{nombre_usuario}_{Usuario.query.count()}"
            
            nuevo_usuario = Usuario(
                nombre_usuario=nombre_usuario,
                email=email,
                rol='cliente',
                nombre_completo=f"{nombre} {apellido}",
                telefono=telefono,
                direccion=direccion,
                activo=True
            )
            nuevo_usuario.set_password(password)
            db.session.add(nuevo_usuario)
            db.session.flush()
            
            # Crear registro de cliente vinculado al usuario
            nuevo_cliente = Cliente(
                nombre=nombre,
                apellido=apellido,
                email=email,
                telefono=telefono,
                direccion=direccion,
                id_usuario=nuevo_usuario.id_usuario
            )
            db.session.add(nuevo_cliente)
            db.session.commit()
            
            flash('¡Cuenta creada exitosamente! Ahora puedes iniciar sesión.', 'success')
            return redirect(url_for('login'))
        
        return render_template('registro.html')
    
    @app.route('/logout')
    @login_required
    def logout():
        logout_user()
        return redirect(url_for('login'))
    
    # Dashboard
    @app.route('/dashboard')
    @login_required
    @cachear_ruta(ttl=60)  # Sprint 3 - PB-06: caché 60 s por usuario
    def dashboard():
        # Si es cliente, mostrar dashboard de cliente
        if current_user.es_cliente:
            # Obtener cliente vinculado al usuario
            cliente = Cliente.query.filter_by(id_usuario=current_user.id_usuario).first()
            if cliente:
                mis_proyectos = Proyecto.query.filter_by(id_cliente=cliente.id_cliente).order_by(
                    Proyecto.fecha_solicitud.desc()
                ).all()
            else:
                mis_proyectos = []
            
            return render_template('dashboard_cliente.html', mis_proyectos=mis_proyectos)
        
        # Dashboard de administrador/trabajador
        # (Sprint 2 - PB-04) Conteos consolidados en UNA sola consulta
        # (UNION ALL), en lugar de 3 consultas independientes a la BD.
        filas_conteo = db.session.query(
            db.func.count(Cliente.id_cliente)
        ).union_all(
            db.session.query(db.func.count(Proyecto.id_proyecto))
        ).union_all(
            db.session.query(db.func.count(Plano.id_plano))
        ).union_all(
            # Sprint 4 (PB-14): solicitudes online pendientes de atender
            db.session.query(db.func.count(Proyecto.id_proyecto)).filter(
                Proyecto.estado == 'solicitado'
            )
        ).all()
        total_clientes, total_proyectos, total_planos, total_solicitudes = (
            fila[0] for fila in filas_conteo
        )
        
        # Calcular total de insumos (suma de cantidades)
        total_insumos = db.session.query(db.func.sum(Inventario.cantidad)).scalar() or 0
        
        # Calcular total de facturas (valor monetario)
        total_facturas = db.session.query(db.func.sum(Factura.total)).filter(
            Factura.estado_pago != 'cancelada'
        ).scalar() or 0
        
        # Obtener proyectos recientes (ordenados por fecha_solicitud)
        # (Sprint 2 - PB-04) selectinload evita el patrón N+1 al acceder
        # a proyecto.cliente en la plantilla (1 consulta extra en vez de 5).
        proyectos_recientes = Proyecto.query.options(
            selectinload(Proyecto.cliente)
        ).order_by(
            Proyecto.fecha_solicitud.desc()
        ).limit(5).all()
        
        # Sprint 7: datos de las tarjetas de alerta del dashboard
        materiales_bajo_minimo = Inventario.query.join(Material).filter(
            Inventario.cantidad <= Material.stock_minimo).count()
        _, _, resumen_inventario = _prediccion_inventario()

        return render_template('dashboard.html',
                             total_clientes=total_clientes,
                             total_proyectos=total_proyectos,
                             total_planos=total_planos,
                             total_insumos=total_insumos,
                             total_facturas=total_facturas,
                             total_solicitudes=total_solicitudes,
                             proyectos_recientes=proyectos_recientes,
                             materiales_bajo_minimo=materiales_bajo_minimo,
                             resumen_inventario=resumen_inventario)
    
    # Gestión de Clientes
    @app.route('/clientes')
    @login_required
    def clientes():
        search = request.args.get('search', '').strip()
        page = request.args.get('page', 1, type=int)

        consulta = Cliente.query.filter(Cliente.activo == True)  # noqa: E712
        if search:
            patron = f'%{search}%'
            # Sprint 4 (PB-15): búsqueda ampliada a teléfono
            consulta = consulta.filter(
                db.or_(
                    Cliente.nombre.ilike(patron),
                    Cliente.apellido.ilike(patron),
                    Cliente.email.ilike(patron),
                    Cliente.telefono.ilike(patron)
                )
            )

        # Sprint 4 (PB-15): paginación de 25 por página
        paginacion = consulta.order_by(Cliente.apellido, Cliente.nombre).paginate(
            page=page, per_page=25, error_out=False
        )

        return render_template(
            'clientes.html',
            clientes=paginacion.items,
            paginacion=paginacion,
            search=search
        )
    
    @app.route('/clientes/crear', methods=['GET', 'POST'])
    @login_required
    def crear_cliente():
        if request.method == 'POST':
            nombre_ok, nombre, nombre_error = textos.validar_nombre(
                request.form['nombre'], 'El nombre')
            apellido_ok, apellido, apellido_error = textos.validar_nombre(
                request.form['apellido'], 'El apellido')
            if not (nombre_ok and apellido_ok):
                flash(nombre_error or apellido_error, 'error')
                return redirect(url_for('crear_cliente'))
            telefono_ok, telefono, telefono_error = telefonos.validar_telefono(
                request.form['telefono'])
            if not telefono_ok:
                flash('Teléfono inválido: %s' % telefono_error, 'error')
                return redirect(url_for('crear_cliente'))
            cliente = Cliente(
                nombre=nombre,
                apellido=apellido,
                email=request.form['email'],
                telefono=telefono,
                direccion=request.form['direccion']
            )
            db.session.add(cliente)
            db.session.commit()
            flash('Cliente creado exitosamente', 'success')
            return redirect(url_for('clientes'))
        
        return render_template('crear_cliente.html')
    
    @app.route('/clientes/editar/<int:id>', methods=['GET', 'POST'])
    @login_required
    def editar_cliente(id):
        cliente = Cliente.query.get_or_404(id)
        
        if request.method == 'POST':
            nombre_ok, nombre, nombre_error = textos.validar_nombre(
                request.form['nombre'], 'El nombre')
            apellido_ok, apellido, apellido_error = textos.validar_nombre(
                request.form['apellido'], 'El apellido')
            if not (nombre_ok and apellido_ok):
                flash(nombre_error or apellido_error, 'error')
                return redirect(url_for('editar_cliente', id=id))
            telefono_ok, telefono, telefono_error = telefonos.validar_telefono(
                request.form['telefono'])
            if not telefono_ok:
                flash('Teléfono inválido: %s' % telefono_error, 'error')
                return redirect(url_for('editar_cliente', id=id))
            cliente.nombre = nombre
            cliente.apellido = apellido
            cliente.email = request.form['email']
            cliente.telefono = telefono
            cliente.direccion = request.form['direccion']
            db.session.commit()
            flash('Cliente actualizado exitosamente', 'success')
            return redirect(url_for('clientes'))
        
        return render_template('editar_cliente.html', cliente=cliente)
    
    @app.route('/clientes/eliminar/<int:id>')
    @login_required
    def eliminar_cliente(id):
        cliente = Cliente.query.get_or_404(id)
        # Sprint 9: eliminacion logica (se conserva el historial)
        cliente.activo = False
        db.session.commit()
        flash('Cliente desactivado exitosamente. Su historial se conserva.',
              'success')
        return redirect(url_for('clientes'))

    @app.route('/clientes/<int:id>')
    @login_required
    def detalle_cliente(id):
        """Sprint 4 (PB-15): ficha de cliente 360° (datos, historial y saldos)."""
        if not (current_user.es_admin or current_user.es_trabajador):
            flash('No tienes permiso para ver esta ficha', 'error')
            return redirect(url_for('dashboard'))

        cliente = Cliente.query.get_or_404(id)

        proyectos = Proyecto.query.filter_by(
            id_cliente=id
        ).order_by(Proyecto.fecha_solicitud.desc()).all()

        facturas = Factura.query.filter_by(
            id_cliente=id
        ).order_by(Factura.fecha_factura.desc()).all()

        # Totales en una sola consulta agregada (sin N+1)
        totales = db.session.query(
            db.func.coalesce(db.func.sum(Factura.total), 0),
            db.func.coalesce(db.func.sum(
                db.case((Factura.estado_pago == 'pagada', Factura.total), else_=0)
            ), 0),
            db.func.coalesce(db.func.sum(
                db.case(
                    (Factura.estado_pago.in_(('pendiente', 'vencida')), Factura.total),
                    else_=0
                )
            ), 0)
        ).filter(
            Factura.id_cliente == id,
            Factura.estado_pago != 'cancelada'
        ).one()

        total_facturado, total_pagado, total_pendiente = (
            float(total or 0) for total in totales
        )

        return render_template(
            'detalle_cliente.html',
            cliente=cliente,
            proyectos=proyectos,
            facturas=facturas,
            total_facturado=total_facturado,
            total_pagado=total_pagado,
            total_pendiente=total_pendiente
        )

    # =========================================================================
    # SPRINT 4 (PB-14) - SOLICITUDES ONLINE SIN CUENTA
    # =========================================================================

    TIPOS_SERVICIO_VALIDOS = ('render', 'topografia', 'plano', 'correccion')
    _limites_solicitud = {}
    _limites_lock = threading.Lock()

    def _limitar_solicitudes(ip):
        """Máximo 3 solicitudes por IP cada 10 minutos (ventana deslizante)."""
        ahora = time.time()
        ventana = 600
        maximo = 3
        with _limites_lock:
            marcas = [m for m in _limites_solicitud.get(ip, []) if ahora - m < ventana]
            if len(marcas) >= maximo:
                _limites_solicitud[ip] = marcas
                espera = max(1, int(ventana - (ahora - marcas[0])) + 1)
                return False, espera
            marcas.append(ahora)
            _limites_solicitud[ip] = marcas
        return True, 0

    def _obtener_o_crear_cliente(datos):
        """Reutiliza el cliente por email (sin duplicados) o lo crea."""
        cliente = Cliente.query.filter(
            db.func.lower(Cliente.email) == datos['email'].lower()
        ).first()

        if cliente:
            cliente.activo = True  # si estaba desactivado, se reactiva
            if not cliente.telefono and datos.get('telefono'):
                cliente.telefono = datos['telefono']
            if not cliente.direccion and datos.get('direccion'):
                cliente.direccion = datos['direccion']
            return cliente

        usuario = Usuario.query.filter(
            db.func.lower(Usuario.email) == datos['email'].lower()
        ).first()

        cliente = Cliente(
            nombre=datos['nombre'],
            apellido=datos['apellido'],
            email=datos['email'],
            telefono=datos['telefono'],
            direccion=datos['direccion'],
            id_usuario=usuario.id_usuario if usuario else None
        )
        db.session.add(cliente)
        db.session.flush()
        return cliente

    def _validar_solicitud(form):
        campos = (
            'nombre', 'apellido', 'email', 'telefono', 'direccion',
            'tipo_servicio', 'nombre_proyecto', 'descripcion'
        )
        datos = {campo: (form.get(campo) or '').strip() for campo in campos}
        datos['email'] = datos['email'].lower()
        errores = {}

        for campo, etiqueta in (
            ('nombre', 'El nombre'), ('apellido', 'El apellido'),
            ('telefono', 'El teléfono'), ('direccion', 'La dirección'),
            ('nombre_proyecto', 'El nombre del proyecto'),
            ('descripcion', 'La descripción')
        ):
            if not datos[campo]:
                errores[campo] = f'{etiqueta} es obligatorio.'

        for campo, etiqueta in (('nombre', 'El nombre'),
                                ('apellido', 'El apellido')):
            if campo not in errores:
                ok, limpio, error = textos.validar_nombre(
                    datos[campo], etiqueta)
                if ok:
                    datos[campo] = limpio
                else:
                    errores[campo] = error

        if datos['telefono'] and 'telefono' not in errores:
            telefono_ok, telefono, telefono_error = telefonos.validar_telefono(
                datos['telefono'])
            if telefono_ok:
                datos['telefono'] = telefono
            else:
                errores['telefono'] = telefono_error

        if not datos['email']:
            errores['email'] = 'El email es obligatorio.'
        elif not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', datos['email']):
            errores['email'] = 'Ingrese un email válido.'

        if datos['tipo_servicio'] not in TIPOS_SERVICIO_VALIDOS:
            errores['tipo_servicio'] = 'Seleccione un tipo de servicio válido.'

        return datos, errores

    def _guardar_adjunto_solicitud(archivo, errores):
        """Valida y guarda el adjunto (10 MB). Devuelve nombre o None."""
        if not archivo or not archivo.filename:
            return None

        if not allowed_file(archivo.filename):
            errores['archivo_solicitud'] = (
                'Formato no permitido. Use PDF, DWG, DXF, JPG o PNG.'
            )
            return None

        # Tamaño real del archivo (máximo 10 MB para solicitudes públicas)
        archivo.seek(0, os.SEEK_END)
        tamano = archivo.tell()
        archivo.seek(0)
        if tamano > 10 * 1024 * 1024:
            errores['archivo_solicitud'] = 'El archivo supera el límite de 10 MB.'
            return None

        filename = secure_filename(archivo.filename)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"{timestamp}_{filename}"

        upload_folder = os.path.join(
            app.root_path, app.config['UPLOAD_FOLDER'], 'solicitudes')
        os.makedirs(upload_folder, exist_ok=True)
        archivo.save(os.path.join(upload_folder, filename))
        return filename

    @app.route('/solicitud', methods=['GET', 'POST'])
    def solicitud_publica():
        """
        Sprint 4 (PB-14): solicitud de servicio online sin necesidad de cuenta.
        Crea o reutiliza el cliente por email y registra el proyecto como
        'solicitado'. Cualquier dato de control del POST se ignora.
        """
        if request.method == 'POST':
            # Honeypot: si el campo oculto llega completo, se descarta en silencio
            if (request.form.get('sitio_web') or '').strip():
                return render_template(
                    'solicitud_confirmacion.html', proyecto=None, generica=True
                )

            permitido, espera = _limitar_solicitudes(
                request.remote_addr or 'desconocida'
            )
            if not permitido:
                return render_template(
                    'solicitud_publica.html',
                    datos=request.form,
                    errores={'__global__': (
                        f'Ha enviado varias solicitudes seguidas. '
                        f'Intente de nuevo en {espera} segundos.'
                    )}
                ), 429

            datos, errores = _validar_solicitud(request.form)
            archivo = request.files.get('archivo_solicitud')
            archivo_path = _guardar_adjunto_solicitud(archivo, errores)
            if not archivo_path and 'archivo_solicitud' not in errores:
                errores['archivo_solicitud'] = (
                    'Adjunte el plano del proyecto (PDF, DWG, DXF, JPG o PNG, '
                    'máximo 10 MB).')

            if errores:
                return render_template(
                    'solicitud_publica.html', datos=datos, errores=errores
                ), 400

            cliente = _obtener_o_crear_cliente(datos)
            proyecto = Proyecto(
                id_cliente=cliente.id_cliente,
                nombre_proyecto=datos['nombre_proyecto'],
                descripcion=datos['descripcion'],
                tipo_servicio=datos['tipo_servicio'],
                archivo_solicitud=archivo_path,
                estado='solicitado',
                fecha_solicitud=datetime.utcnow()
            )

            db.session.add(proyecto)
            db.session.commit()

            # Aviso al dueño por Telegram (si está configurado en el entorno)
            _notificar_telegram(
                'Nueva solicitud web #%s\n'
                '%s %s — %s\n'
                'Proyecto: %s\n'
                'Tel: %s · %s\n'
                'Ver: /solicitudes'
                % (proyecto.id_proyecto, datos['nombre'], datos['apellido'],
                   datos['tipo_servicio'], datos['nombre_proyecto'],
                   datos['telefono'], datos['email'])
            )

            return redirect(url_for('solicitud_enviada', id=proyecto.id_proyecto))

        return render_template('solicitud_publica.html', datos={}, errores={})

    @app.route('/solicitud/enviada/<int:id>')
    def solicitud_enviada(id):
        """Confirmación pública de la solicitud (sin datos sensibles)."""
        proyecto = Proyecto.query.get_or_404(id)
        return render_template(
            'solicitud_confirmacion.html', proyecto=proyecto, generica=False
        )

    @app.route('/solicitudes')
    @login_required
    def solicitudes():
        """Bandeja de solicitudes online pendientes (admin/gestor)."""
        if not (current_user.es_admin or current_user.es_trabajador):
            flash('No tienes permiso para ver las solicitudes', 'error')
            return redirect(url_for('dashboard'))

        pendientes = Proyecto.query.options(
            joinedload(Proyecto.cliente)
        ).filter_by(
            estado='solicitado'
        ).order_by(
            Proyecto.fecha_solicitud.desc()
        ).all()

        return render_template('solicitudes.html', solicitudes=pendientes)
    
    # Gestión de Proyectos
# =============================================================================
# RUTA PRINCIPAL DE PROYECTOS (Vista según rol)
# =============================================================================

    @app.route('/proyectos')
    @login_required
    def proyectos():
        """
        Vista de proyectos que cambia según el rol del usuario:
        - Cliente: Ve solo sus propias solicitudes
        - Admin/Trabajador: Ve todas las solicitudes pendientes y puede gestionarlas
        """
    
        # Si es cliente, mostrar solo sus proyectos
        if current_user.es_cliente:
            # Buscar el cliente asociado al usuario
            cliente = Cliente.query.filter_by(email=current_user.email).first()
        
            if cliente:
                mis_proyectos = Proyecto.query.filter_by(
                    id_cliente=cliente.id_cliente
                ).order_by(Proyecto.fecha_solicitud.desc()).all()
            else:
                mis_proyectos = []
        
            return render_template('proyectos_cliente.html', 
                                 proyectos=mis_proyectos)
    
        # Si es admin o trabajador, mostrar solicitudes pendientes y todas
        else:
            # Filtros opcionales
            estado_filter = request.args.get('estado', 'solicitado')
            search = request.args.get('search', '')
        
            query = Proyecto.query
        
            # Filtrar por estado (por defecto 'solicitado')
            if estado_filter and estado_filter != 'todas':
                query = query.filter_by(estado=estado_filter)
        
            # Búsqueda por nombre
            if search:
                query = query.filter(Proyecto.nombre_proyecto.contains(search))
        
            # (Sprint 2 - PB-04) selectinload precarga el cliente de cada
            # proyecto: la plantilla accede a proyecto.cliente.nombre_completo
            # y sin esto se disparaba una consulta por fila (N+1).
            proyectos = query.options(
                selectinload(Proyecto.cliente)
            ).order_by(Proyecto.fecha_solicitud.desc()).all()
        
            # (Sprint 2 - PB-04) Conteos por estado en UNA sola consulta
            # con GROUP BY, en lugar de 4 consultas count() separadas.
            conteos_filas = db.session.query(
                Proyecto.estado, db.func.count(Proyecto.id_proyecto)
            ).group_by(Proyecto.estado).all()
            conteos_por_estado = dict(conteos_filas)
            pendientes_count = conteos_por_estado.get('solicitado', 0)
            cotizados_count = conteos_por_estado.get('cotizado', 0)
            aprobados_count = conteos_por_estado.get('aprobado', 0)
            en_progreso_count = conteos_por_estado.get('en_progreso', 0)
        
            return render_template('proyectos_admin.html',
                                 proyectos=proyectos,
                                 estado_filter=estado_filter,
                                 search=search,
                                 pendientes_count=pendientes_count,
                                 cotizados_count=cotizados_count,
                                 aprobados_count=aprobados_count,
                                 en_progreso_count=en_progreso_count)


    # =============================================================================
    # CREAR SOLICITUD DE SERVICIO (Solo Cliente)
    # =============================================================================

    @app.route('/proyectos/solicitar', methods=['GET', 'POST'])
    @login_required
    def solicitar_servicio():
        """
        Formulario para que el cliente solicite un nuevo servicio
        """
    
        # Solo clientes pueden solicitar servicios
        if not current_user.es_cliente:
            flash('Solo los clientes pueden solicitar servicios', 'error')
            return redirect(url_for('proyectos'))
    
        if request.method == 'POST':
            # Buscar el cliente asociado al usuario
            cliente = Cliente.query.filter_by(email=current_user.email).first()
        
            if not cliente:
                flash('No se encontró un perfil de cliente asociado. Contacte al administrador.', 'error')
                return redirect(url_for('dashboard'))
        
            # Obtener datos del formulario
            tipo_servicio = request.form.get('tipo_servicio')
            nombre_proyecto = request.form.get('nombre_proyecto')
            descripcion = request.form.get('descripcion')
        
            # Validaciones
            if not all([tipo_servicio, nombre_proyecto, descripcion]):
                flash('Por favor complete todos los campos obligatorios', 'error')
                return redirect(url_for('solicitar_servicio'))
        
            # Manejar archivo adjunto
            archivo_path = None
            if 'archivo_solicitud' in request.files:
                file = request.files['archivo_solicitud']
                if file and file.filename and allowed_file(file.filename):
                    filename = secure_filename(file.filename)
                    # Agregar timestamp para evitar duplicados
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    filename = f"{timestamp}_{filename}"
                
                    # Crear directorio si no existe
                    upload_folder = os.path.join(app.config['UPLOAD_FOLDER'], 'solicitudes')
                    os.makedirs(upload_folder, exist_ok=True)
                
                    filepath = os.path.join(upload_folder, filename)
                    file.save(filepath)
                    archivo_path = filename
        
            # Crear nuevo proyecto (solicitud)
            nuevo_proyecto = Proyecto(
                id_cliente=cliente.id_cliente,
                nombre_proyecto=nombre_proyecto,
                descripcion=descripcion,
                tipo_servicio=tipo_servicio,
                archivo_solicitud=archivo_path,
                estado='solicitado',
                fecha_solicitud=datetime.utcnow()
            )
        
            db.session.add(nuevo_proyecto)
            db.session.commit()
        
            flash(f'Solicitud de {tipo_servicio} enviada exitosamente. En breve recibirás una cotización.', 'success')
            return redirect(url_for('proyectos'))
    
        # GET: Mostrar formulario
        return render_template('solicitar_servicio.html')


    # =============================================================================
    # VER DETALLE DE PROYECTO (Admin/Trabajador y Cliente dueño)
    # =============================================================================

    @app.route('/proyectos/<int:id>')
    @login_required
    def detalle_proyecto(id):
        """
        Muestra el detalle de un proyecto
        """
        proyecto = Proyecto.query.get_or_404(id)
    
        # Si es cliente, verificar que sea su proyecto
        if current_user.es_cliente:
            cliente = Cliente.query.filter_by(email=current_user.email).first()
            if not cliente or proyecto.id_cliente != cliente.id_cliente:
                flash('No tienes permiso para ver este proyecto', 'error')
                return redirect(url_for('proyectos'))
    
        return render_template('detalle_proyecto.html', proyecto=proyecto)


    # =============================================================================
    # APROBAR/COTIZAR PROYECTO (Solo Admin/Trabajador)
    # =============================================================================

    @app.route('/proyectos/<int:id>/aprobar', methods=['GET', 'POST'])
    @login_required
    def aprobar_proyecto(id):
        """
        Permite al admin/trabajador cotizar un proyecto
        """
    
        # Solo admin y trabajador pueden aprobar
        if not (current_user.es_admin or current_user.es_trabajador):
            flash('No tienes permiso para realizar esta acción', 'error')
            return redirect(url_for('proyectos'))
    
        proyecto = Proyecto.query.get_or_404(id)
    
        if request.method == 'POST':
            presupuesto = request.form.get('presupuesto')
            fecha_estimada = request.form.get('fecha_fin')
            notas = request.form.get('notas')

            # Sprint 9: permitir adjuntar el plano desde la cotizacion cuando
            # el proyecto llego sin archivo (solicitudes antiguas o sin plano).
            archivo_plano = request.files.get('archivo_plano')
            if archivo_plano and archivo_plano.filename:
                if not allowed_file(archivo_plano.filename):
                    flash('Formato no permitido. Use PDF, DWG, DXF, JPG o PNG.',
                          'error')
                    return redirect(url_for('aprobar_proyecto', id=id))
                nombre_seguro = secure_filename(archivo_plano.filename)
                marca = datetime.now().strftime('%Y%m%d_%H%M%S_')
                destino = _carpeta_planos()
                os.makedirs(destino, exist_ok=True)
                archivo_plano.save(os.path.join(destino, marca + nombre_seguro))
                proyecto.archivo_solicitud = marca + nombre_seguro
                flash('Plano adjuntado al proyecto.', 'success')
        
            # Validaciones
            if not presupuesto:
                flash('El presupuesto es obligatorio', 'error')
                return redirect(url_for('aprobar_proyecto', id=id))
        
            try:
                presupuesto = float(presupuesto)
            except ValueError:
                flash('El presupuesto debe ser un número válido', 'error')
                return redirect(url_for('aprobar_proyecto', id=id))
        
            # Actualizar proyecto
            proyecto.presupuesto = presupuesto
            proyecto.estado = 'cotizado'
            proyecto.notas = notas
        
            if fecha_estimada:
                proyecto.fecha_fin = datetime.strptime(fecha_estimada, '%Y-%m-%d').date()
        
            db.session.commit()
        
            flash(f'Proyecto cotizado exitosamente. Presupuesto: ${presupuesto:.2f}', 'success')
            return redirect(url_for('proyectos'))
    
        # GET: Mostrar formulario de cotización
        # Calcular precio base según tipo de servicio
        precio_base = 0
        if proyecto.tipo_servicio in ['plano', 'correccion']:
            precio_base = 15.00
    
        return render_template('aprobar_proyecto.html', 
                             proyecto=proyecto,
                             precio_base=precio_base,
                             auto_calc=request.args.get('auto') == '1')


    # =============================================================================
    # SPRINT 5 (PB-10) - CUBICACIÓN Y COTIZACIÓN AUTOMÁTICA
    # Calcula el área de impresión de un plano (PDF/DXF) y propone un precio.
    # Solo sugiere: no escribe en la base. El admin guarda con el formulario
    # de cotización existente (presupuesto + estado 'cotizado').
    # =============================================================================

    def _carpeta_planos():
        return os.path.abspath(os.path.join(app.root_path, app.config['UPLOAD_FOLDER']))

    def _carpetas_solicitud():
        base = _carpeta_planos()
        return [
            os.path.abspath(os.path.join(base, 'solicitudes')),
            os.path.abspath(os.path.join(app.static_folder, 'uploads', 'solicitudes')),
        ]

    def _archivo_dentro(carpeta, nombre):
        """Ruta absoluta si el archivo existe dentro de la carpeta (anti-traversal)."""
        ruta = os.path.abspath(os.path.join(carpeta, nombre))
        if not ruta.startswith(carpeta + os.sep):
            return None
        return ruta if os.path.isfile(ruta) else None

    def _candidatos_planos(proyecto):
        """Planos subidos (más recientes primero) y después el adjunto de la solicitud."""
        candidatos = []
        planos = sorted(proyecto.planos,
                        key=lambda p: p.fecha_subida or datetime.min,
                        reverse=True)
        for plano in planos:
            candidatos.append((plano.archivo, _archivo_dentro(_carpeta_planos(), plano.archivo)))
        if proyecto.archivo_solicitud:
            for carpeta in _carpetas_solicitud():
                ruta = _archivo_dentro(carpeta, proyecto.archivo_solicitud)
                if ruta:
                    candidatos.append((proyecto.archivo_solicitud, ruta))
                    break
        return candidatos

    def _datos_material_para_cotizar(material):
        if material is None:
            return None
        inventario = Inventario.query.filter_by(id_material=material.id_material).first()
        return {
            'nombre': material.nombre_material,
            'precio_compra': float(material.precio_compra or 0),
            'unidad': material.unidad_medida,
            'stock': inventario.cantidad if inventario else None,
        }

    @app.route('/proyectos/<int:id>/cotizacion-automatica', methods=['POST'])
    @login_required
    def cotizacion_automatica(id):
        """Calcula área y precio sugerido. No modifica datos del proyecto."""
        if not (current_user.es_admin or current_user.es_trabajador):
            return jsonify({'ok': False, 'mensaje': 'No tienes permiso para cotizar'}), 403

        proyecto = Proyecto.query.get_or_404(id)
        candidatos = _candidatos_planos(proyecto)

        motivo = 'Sube un plano PDF/DXF o adjunta el archivo a la solicitud para calcular'
        elegido = None
        for nombre, ruta in candidatos:
            if not ruta:
                motivo = 'El archivo %s no está disponible en el servidor' % nombre
                continue
            extension = os.path.splitext(nombre)[1].lower().lstrip('.')
            if extension not in cotizador_auto.EXTENSIONES_ANALIZABLES:
                motivo = 'El archivo %s no es analizable; se necesitan PDF o DXF' % nombre
                continue
            elegido = (nombre, ruta)
            break

        if elegido is None:
            return jsonify({'ok': False, 'mensaje': motivo})

        analisis = cotizador_auto.analizar_archivo(elegido[1])
        if not analisis.get('ok'):
            return jsonify({'ok': False, 'archivo': elegido[0],
                            'mensaje': analisis.get('mensaje', 'No se pudo analizar el archivo')})

        formato = analisis.get('formato_iso')
        consulta_papel = Material.query.filter_by(categoria='papel', activo=True)
        material_papel = None
        if formato in ('A0', 'A1', 'A2', 'A3', 'A4'):
            material_papel = consulta_papel.filter_by(subcategoria=formato).first()
        material_papel = (material_papel
                          or consulta_papel.filter_by(subcategoria='A0').first()
                          or consulta_papel.first())
        consulta_tinta = Material.query.filter_by(categoria='tinta', activo=True)
        material_tinta = (consulta_tinta.filter_by(subcategoria='negro').first()
                          or consulta_tinta.first())

        desglose = cotizador_auto.calcular_precio(
            analisis.get('area_m2', 0.0),
            _datos_material_para_cotizar(material_papel),
            _datos_material_para_cotizar(material_tinta),
            app.config['COTIZACION_TARIFA_M2'],
            app.config['COTIZACION_MARGEN_PCT'],
            app.config['COTIZACION_RENDIMIENTO_ROLLO_M2'],
            app.config['COTIZACION_RENDIMIENTO_CARTUCHO_M2'],
        )
        if not desglose.get('ok'):
            return jsonify({'ok': False,
                            'mensaje': desglose.get('mensaje', 'No se pudo calcular el precio')})

        return jsonify({
            'ok': True,
            'archivo': elegido[0],
            'analisis': analisis,
            'desglose': desglose,
            'texto_notas': cotizador_auto.texto_desglose(analisis, desglose),
        })


    # =============================================================================
    # RECHAZAR PROYECTO (Solo Admin/Trabajador)
    # =============================================================================

    @app.route('/proyectos/<int:id>/rechazar', methods=['POST'])
    @login_required
    def rechazar_proyecto(id):
        """
        Permite al admin/trabajador rechazar un proyecto
        """
    
        # Solo admin y trabajador pueden rechazar
        if not (current_user.es_admin or current_user.es_trabajador):
            flash('No tienes permiso para realizar esta acción', 'error')
            return redirect(url_for('proyectos'))
    
        proyecto = Proyecto.query.get_or_404(id)
    
        motivo = request.form.get('motivo_rechazo', '')
    
        proyecto.estado = 'rechazado'
        proyecto.notas = f"Rechazado. Motivo: {motivo}" if motivo else "Rechazado"
    
        db.session.commit()
    
        flash(f'Proyecto "{proyecto.nombre_proyecto}" rechazado', 'success')
        return redirect(url_for('proyectos'))

    @app.route('/proyectos/<int:id>/eliminar', methods=['POST'])
    @login_required
    def eliminar_proyecto(id):
        """Sprint 10: eliminacion logica de un proyecto (estado rechazado).

        No se borra la fila: se conservan planos, facturas e historial.
        """
        if not (current_user.es_admin or current_user.es_trabajador):
            flash('No tienes permiso para realizar esta acción', 'error')
            return redirect(url_for('proyectos'))

        proyecto = Proyecto.query.get_or_404(id)
        if proyecto.estado == 'rechazado':
            flash('El proyecto ya estaba eliminado.', 'info')
            return redirect(url_for('proyectos'))

        proyecto.estado = 'rechazado'
        proyecto.notas = ((proyecto.notas or '') +
                          ' Eliminado (lógico) desde el panel.').strip()
        db.session.commit()
        flash('Proyecto eliminado. Su historial se conserva.', 'success')
        return redirect(url_for('proyectos'))


    # =============================================================================
    # MARCAR PROYECTO COMO APROBADO (Cliente acepta cotización)
    # =============================================================================

    @app.route('/proyectos/<int:id>/aceptar-cotizacion', methods=['POST'])
    @login_required
    def aceptar_cotizacion(id):
        """
        Permite al cliente aceptar la cotización y mover el proyecto a 'aprobado'
        """
    
        if not current_user.es_cliente:
            flash('Solo el cliente puede aceptar cotizaciones', 'error')
            return redirect(url_for('proyectos'))
    
        proyecto = Proyecto.query.get_or_404(id)
    
        # Verificar que es el cliente dueño
        cliente = Cliente.query.filter_by(email=current_user.email).first()
        if not cliente or proyecto.id_cliente != cliente.id_cliente:
            flash('No tienes permiso para realizar esta acción', 'error')
            return redirect(url_for('proyectos'))
    
        # Verificar que el proyecto está cotizado
        if proyecto.estado != 'cotizado':
            flash('Este proyecto no tiene una cotización pendiente', 'error')
            return redirect(url_for('proyectos'))
    
        # Cambiar estado a aprobado
        proyecto.estado = 'aprobado'
        proyecto.fecha_inicio = date.today()
    
        db.session.commit()
    
        flash(f'Cotización aceptada. El proyecto comenzará pronto.', 'success')
        return redirect(url_for('proyectos'))


    # =============================================================================
    # MARCAR PROYECTO EN PROGRESO (Admin/Trabajador inicia trabajo)
    # =============================================================================

    @app.route('/proyectos/<int:id>/iniciar', methods=['POST'])
    @login_required
    def iniciar_proyecto(id):
        """
        Cambia el estado del proyecto a 'en_progreso'
        """
    
        if not (current_user.es_admin or current_user.es_trabajador):
            flash('No tienes permiso para realizar esta acción', 'error')
            return redirect(url_for('proyectos'))
    
        proyecto = Proyecto.query.get_or_404(id)
    
        if proyecto.estado != 'aprobado':
            flash('Solo se pueden iniciar proyectos aprobados', 'error')
            return redirect(url_for('proyectos'))
    
        proyecto.estado = 'en_progreso'
        if not proyecto.fecha_inicio:
            proyecto.fecha_inicio = date.today()
    
        db.session.commit()
    
        flash(f'Proyecto "{proyecto.nombre_proyecto}" iniciado', 'success')
        return redirect(url_for('proyectos'))


    # =============================================================================
    # MARCAR PROYECTO COMO EJECUTADO (Admin/Trabajador finaliza)
    # =============================================================================

    @app.route('/proyectos/<int:id>/finalizar', methods=['POST'])
    @login_required
    def finalizar_proyecto(id):
        """
        Cambia el estado del proyecto a 'ejecutado'
        """
    
        if not (current_user.es_admin or current_user.es_trabajador):
            flash('No tienes permiso para realizar esta acción', 'error')
            return redirect(url_for('proyectos'))
    
        proyecto = Proyecto.query.get_or_404(id)
    
        if proyecto.estado != 'en_progreso':
            flash('Solo se pueden finalizar proyectos en progreso', 'error')
            return redirect(url_for('proyectos'))
    
        proyecto.estado = 'ejecutado'
    
        db.session.commit()
    
        flash(f'Proyecto "{proyecto.nombre_proyecto}" finalizado exitosamente', 'success')
        return redirect(url_for('proyectos'))
    
    # Gestión de Planos
    def _ruta_archivo_plano(plano):
        """Ruta absoluta del archivo del plano (None si no tiene archivo)."""
        if not plano or not plano.archivo:
            return None
        return os.path.abspath(os.path.join(
            app.root_path, app.config['UPLOAD_FOLDER'], plano.archivo))

    @app.route('/planos')
    @login_required
    def planos():
        search = request.args.get('search', '')
        tipo = request.args.get('tipo', '')
        
        query = Plano.query.join(Proyecto).join(Cliente).filter(
            Plano.activo == True)  # noqa: E712
        
        if search:
            query = query.filter(
                db.or_(
                    Plano.nombre_plano.contains(search),
                    Proyecto.nombre_proyecto.contains(search),
                    Cliente.nombre.contains(search)
                )
            )
        
        if tipo:
            query = query.join(TipoPlano).filter(TipoPlano.id_tipo_plano == tipo)
        
        # (Sprint 2 - PB-04) Precarga de relaciones: la plantilla accede a
        # plano.proyecto y plano.tipo_plano por fila (N+1 sin esto).
        planos = query.options(
            selectinload(Plano.proyecto),
            selectinload(Plano.tipo_plano),
        ).all()
        tipos_plano = TipoPlano.query.all()
        
        return render_template('planos.html', planos=planos, tipos_plano=tipos_plano, search=search, tipo=tipo)
    
    @app.route('/planos/subir', methods=['GET', 'POST'])
    @login_required
    def subir_plano():
        if request.method == 'POST':
            try:
                # Validar que se haya enviado un archivo
                if 'archivo' not in request.files:
                    flash('No se seleccionó ningún archivo', 'error')
                    proyectos = Proyecto.query.all()
                    tipos_plano = TipoPlano.query.all()
                    return render_template('subir_plano.html', proyectos=proyectos, tipos_plano=tipos_plano)
                
                archivo = request.files['archivo']
                if archivo.filename == '':
                    flash('No se seleccionó ningún archivo', 'error')
                    proyectos = Proyecto.query.all()
                    tipos_plano = TipoPlano.query.all()
                    return render_template('subir_plano.html', proyectos=proyectos, tipos_plano=tipos_plano)
                
                # Validar tipo de archivo
                if archivo and allowed_file(archivo.filename):
                    filename = secure_filename(archivo.filename)
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_')
                    filename = timestamp + filename
                    
                    # Crear directorio si no existe (siempre bajo la raiz de la app)
                    upload_path = os.path.abspath(os.path.join(
                        app.root_path, app.config['UPLOAD_FOLDER']))
                    os.makedirs(upload_path, exist_ok=True)
                    
                    # Guardar archivo
                    file_path = os.path.join(upload_path, filename)
                    archivo.save(file_path)
                    
                    # Crear registro en base de datos
                    plano = Plano(
                        id_proyecto=int(request.form['id_proyecto']),
                        id_tipo_plano=int(request.form['id_tipo_plano']),
                        id_usuario=current_user.id_usuario,
                        nombre_plano=request.form['nombre_plano'],
                        archivo=filename
                    )
                    db.session.add(plano)
                    db.session.commit()

                    # Sprint 6 (PB-13): verificacion de calidad NO bloqueante.
                    # El plano ya quedo guardado; solo se informan advertencias.
                    try:
                        calidad = calidad_planos.verificar_archivo(
                            file_path, app.config['CALIDAD_DPI_MINIMO'])
                        advertencias = calidad_planos.resumen_advertencias(calidad)
                    except Exception:
                        advertencias = []
                    if advertencias:
                        flash('Plano guardado con advertencias de calidad: '
                              + ' | '.join(advertencias), 'error')
                    else:
                        flash('Plano subido exitosamente (calidad verificada sin advertencias)',
                              'success')
                    return redirect(url_for('planos'))
                else:
                    flash('Tipo de archivo no permitido. Formatos válidos: PDF, DWG, DXF, JPG, PNG', 'error')
                    proyectos = Proyecto.query.all()
                    tipos_plano = TipoPlano.query.all()
                    return render_template('subir_plano.html', proyectos=proyectos, tipos_plano=tipos_plano)
                    
            except Exception as e:
                db.session.rollback()
                flash(f'Error al subir el plano: {str(e)}', 'error')
                proyectos = Proyecto.query.all()
                tipos_plano = TipoPlano.query.all()
                return render_template('subir_plano.html', proyectos=proyectos, tipos_plano=tipos_plano)
        
        proyectos = Proyecto.query.all()
        tipos_plano = TipoPlano.query.all()
        return render_template('subir_plano.html', proyectos=proyectos, tipos_plano=tipos_plano)
    
    @app.route('/planos/ver/<int:id>')
    @login_required
    def ver_plano(id):
        plano = Plano.query.get_or_404(id)
        archivo_path = _ruta_archivo_plano(plano)
        
        if archivo_path and os.path.exists(archivo_path):
            return send_file(archivo_path, as_attachment=False)
        else:
            flash('Archivo no encontrado: vuelva a subir el plano.', 'error')
            return redirect(url_for('planos'))
    
    @app.route('/planos/descargar/<int:id>')
    @login_required
    def descargar_plano(id):
        plano = Plano.query.get_or_404(id)
        archivo_path = _ruta_archivo_plano(plano)
        
        if archivo_path and os.path.exists(archivo_path):
            return send_file(archivo_path, as_attachment=True,
                             download_name=plano.nombre_plano)
        else:
            flash('Archivo no encontrado: vuelva a subir el plano.', 'error')
            return redirect(url_for('planos'))
    
    @app.route('/planos/editar/<int:id>', methods=['GET', 'POST'])
    @login_required
    def editar_plano(id):
        """Sprint 9: modificar los metadatos del plano (no el archivo)."""
        plano = Plano.query.get_or_404(id)

        if request.method == 'POST':
            nombre = (request.form.get('nombre_plano') or '').strip()
            if not nombre:
                flash('El nombre del plano es obligatorio', 'error')
                return redirect(url_for('editar_plano', id=id))
            plano.nombre_plano = nombre
            try:
                plano.id_tipo_plano = int(request.form.get('id_tipo_plano'))
            except (TypeError, ValueError):
                pass
            db.session.commit()
            flash('Plano actualizado exitosamente', 'success')
            return redirect(url_for('detalle_plano', id=id))

        return render_template('editar_plano.html', plano=plano,
                               tipos_plano=TipoPlano.query.all())

    @app.route('/planos/eliminar/<int:id>')
    @login_required
    def eliminar_plano(id):
        plano = Plano.query.get_or_404(id)
        # Sprint 9: eliminacion logica; el archivo queda en disco
        plano.activo = False
        db.session.commit()
        flash('Plano desactivado exitosamente. El archivo se conserva.',
              'success')
        return redirect(url_for('planos'))
    
    @app.route('/planos/detalle/<int:id>')
    @login_required
    def detalle_plano(id):
        plano = Plano.query.get_or_404(id)
        ruta = _ruta_archivo_plano(plano)
        try:
            calidad = calidad_planos.verificar_archivo(
                ruta, app.config['CALIDAD_DPI_MINIMO'])
        except Exception:
            calidad = []
        return render_template('detalle_plano.html', plano=plano, calidad=calidad)
    
    @app.route('/mis-planos')
    @login_required
    def mis_planos():
        # Solo para clientes - muestra planos de sus proyectos
        if not current_user.es_cliente:
            flash('Esta sección es solo para clientes', 'error')
            return redirect(url_for('dashboard'))
        
        # Obtener cliente vinculado al usuario
        cliente = Cliente.query.filter_by(id_usuario=current_user.id_usuario).first()
        if not cliente:
            planos = []
        else:
            # Obtener planos de los proyectos del cliente
            planos = Plano.query.join(Proyecto).filter(
                Proyecto.id_cliente == cliente.id_cliente
            ).order_by(Plano.fecha_subida.desc()).all()
        
        return render_template('mis_planos.html', planos=planos)
    
    @app.route('/planos/buscar')
    @login_required
    def buscar_planos():
        # Búsqueda avanzada
        nombre = request.args.get('nombre', '')
        proyecto = request.args.get('proyecto', '')
        tipo = request.args.get('tipo', '')
        fecha_desde = request.args.get('fecha_desde', '')
        fecha_hasta = request.args.get('fecha_hasta', '')
        
        query = Plano.query.join(Proyecto).join(Cliente).filter(
            Plano.activo == True)  # noqa: E712
        
        if nombre:
            query = query.filter(Plano.nombre_plano.contains(nombre))
        
        if proyecto:
            query = query.filter(Proyecto.nombre_proyecto.contains(proyecto))
        
        if tipo:
            query = query.join(TipoPlano).filter(TipoPlano.id_tipo_plano == tipo)
        
        if fecha_desde:
            fecha_desde_obj = datetime.strptime(fecha_desde, '%Y-%m-%d')
            query = query.filter(Plano.fecha_subida >= fecha_desde_obj)
        
        if fecha_hasta:
            fecha_hasta_obj = datetime.strptime(fecha_hasta, '%Y-%m-%d')
            query = query.filter(Plano.fecha_subida <= fecha_hasta_obj)
        
        # (Sprint 2 - PB-04) Paginación: antes se cargaba el histórico
        # completo de planos en memoria; ahora se pagina con limit/offset
        # sobre el motor de BD (aprovecha los índices ix_planos_*).
        por_pagina = 20
        total_planos = query.count()
        total_paginas = max(1, -(-total_planos // por_pagina))  # techo
        pagina = request.args.get('pagina', 1, type=int)
        pagina = max(1, min(pagina, total_paginas))
        
        planos = query.options(
            selectinload(Plano.proyecto).selectinload(Proyecto.cliente),
            selectinload(Plano.tipo_plano),
        ).limit(por_pagina).offset((pagina - 1) * por_pagina).all()
        tipos_plano = TipoPlano.query.all()
        
        return render_template('buscar_planos.html', 
                             planos=planos, 
                             tipos_plano=tipos_plano,
                             nombre=nombre,
                             proyecto=proyecto,
                             tipo=tipo,
                             fecha_desde=fecha_desde,
                             fecha_hasta=fecha_hasta,
                             pagina=pagina,
                             total_paginas=total_paginas,
                             total_planos=total_planos)
    
    # Gestión de Inventario
    # =========================================================================
    # SPRINT 6 (PB-11) - INVENTARIO PREDICTIVO
    # Velocidad de consumo con facturas de la ventana configurable, ajuste por
    # proyectos en progreso, punto de reorden y compra sugerida.
    # =========================================================================

    def _ruta_silencios():
        return os.path.join(app.instance_path, 'inventario_alertas.json')

    def _prediccion_inventario():
        hoy = date.today()
        ventana = app.config['INVENTARIO_VENTANA_DIAS']
        desde = datetime.combine(hoy - timedelta(days=ventana), datetime.min.time())

        filas = (
            db.session.query(
                DetalleFactura.id_material,
                db.func.sum(DetalleFactura.cantidad),
                db.func.min(Factura.fecha_factura),
            )
            .join(Factura, Factura.id_factura == DetalleFactura.id_factura)
            .filter(
                DetalleFactura.id_material.isnot(None),
                Factura.fecha_factura >= desde,
                Factura.estado_pago != 'cancelada',
            )
            .group_by(DetalleFactura.id_material)
            .all()
        )
        consumos = {
            id_material: {'total': float(total or 0), 'primera': primera}
            for id_material, total, primera in filas
        }

        existencias = {i.id_material: i.cantidad for i in Inventario.query.all()}
        materiales = []
        for material in Material.query.filter_by(activo=True).all():
            materiales.append({
                'id': material.id_material,
                'nombre': material.nombre_material,
                'stock': existencias.get(material.id_material, 0),
                'stock_minimo': material.stock_minimo or 0,
                'unidad': material.unidad_medida or 'unidad',
                'precio_compra': float(material.precio_compra or 0),
            })

        activos = Proyecto.query.filter_by(estado='en_progreso').count()
        params = {
            'ventana_dias': ventana,
            'dias_reposicion': app.config['INVENTARIO_DIAS_REPOSICION'],
            'dias_seguridad': app.config['INVENTARIO_DIAS_SEGURIDAD'],
            'dias_compra': app.config['INVENTARIO_DIAS_COMPRA'],
            'factor_activo': app.config['INVENTARIO_FACTOR_ACTIVO'],
            'tope_activo': app.config['INVENTARIO_TOPE_ACTIVO'],
        }
        predicciones = inventario_predictivo.calcular_predicciones(
            materiales, consumos, activos, params, hoy)
        silencios = inventario_predictivo.leer_silencios(_ruta_silencios(), hoy)
        inventario_predictivo.aplicar_silencios(predicciones, silencios)

        resumen = {
            'activos': activos,
            'ventana': ventana,
            'dias_compra': app.config['INVENTARIO_DIAS_COMPRA'],
            'ajuste': predicciones[0]['ajuste'] if predicciones else 1.0,
            'riesgo': sum(1 for p in predicciones if p['estado'] == 'riesgo'),
            'sin_historial': sum(1 for p in predicciones if p['estado'] == 'sin_historial'),
            'silenciadas': sum(1 for p in predicciones if p['estado'] == 'silenciada'),
        }
        return predicciones, silencios, resumen

    @app.route('/inventario/alertas/silenciar/<int:id>', methods=['POST'])
    @login_required
    def silenciar_alerta_inventario(id):
        if not (current_user.es_admin or current_user.es_trabajador):
            flash('No tienes permiso para silenciar alertas', 'error')
            return redirect(url_for('inventario'))
        material = Material.query.get_or_404(id)
        datos = inventario_predictivo.leer_silencios(_ruta_silencios())
        hasta = date.today() + timedelta(days=app.config['INVENTARIO_SILENCIO_DIAS'])
        datos[id] = hasta
        if inventario_predictivo.guardar_silencios(_ruta_silencios(), datos):
            flash('Alerta de %s silenciada hasta el %s'
                  % (material.nombre_material, hasta.strftime('%d/%m/%Y')), 'success')
        else:
            flash('No se pudo guardar el silencio de la alerta', 'error')
        return redirect(url_for('inventario'))

    @app.route('/inventario/alertas/reactivar/<int:id>', methods=['POST'])
    @login_required
    def reactivar_alerta_inventario(id):
        if not (current_user.es_admin or current_user.es_trabajador):
            flash('No tienes permiso para reactivar alertas', 'error')
            return redirect(url_for('inventario'))
        material = Material.query.get_or_404(id)
        datos = inventario_predictivo.leer_silencios(_ruta_silencios())
        datos.pop(id, None)
        if inventario_predictivo.guardar_silencios(_ruta_silencios(), datos):
            flash('Alerta de %s reactivada' % material.nombre_material, 'success')
        else:
            flash('No se pudo reactivar la alerta', 'error')
        return redirect(url_for('inventario'))

    @app.route('/inventario')
    @login_required
    def inventario():
        search = request.args.get('search', '')
        categoria = request.args.get('categoria', '')
        
        query = Inventario.query.join(Material)
        
        if search:
            query = query.filter(
                db.or_(
                    Material.nombre_material.contains(search),
                    Material.descripcion.contains(search)
                )
            )
        
        if categoria:
            query = query.filter(Material.categoria == categoria)
        
        # (Sprint 2 - PB-04) selectinload precarga material por fila:
        # inventario.html accede a inventario.material.* 7 veces por registro.
        inventarios = query.options(
            selectinload(Inventario.material)
        ).all()# Obtener materiales con stock bajo
        materiales_bajo_stock = Inventario.query.join(Material).filter(
            Inventario.cantidad <= Material.stock_minimo
        ).all()

        # Sprint 6 (PB-11): prediccion de reabastecimiento
        predicciones, silencios, resumen_prediccion = _prediccion_inventario()
        
        return render_template('inventario.html', 
                             inventarios=inventarios, 
                             materiales_bajo_stock=materiales_bajo_stock,
                             search=search,
                             categoria=categoria,
                             predicciones=predicciones,
                             silencios=silencios,
                             resumen_prediccion=resumen_prediccion)
    
    @app.route('/inventario/materiales')
    @login_required
    def materiales():
        search = request.args.get('search', '')
        categoria = request.args.get('categoria', '')
        
        query = Material.query
        
        if search:
            query = query.filter(
                db.or_(
                    Material.nombre_material.contains(search),
                    Material.descripcion.contains(search)
                )
            )
        
        if categoria:
            query = query.filter(Material.categoria == categoria)
        
        materiales = query.filter(Material.activo == True).all()
        
        return render_template('materiales.html', materiales=materiales, search=search, categoria=categoria)
    
    @app.route('/inventario/materiales/crear', methods=['GET', 'POST'])
    @login_required
    def crear_material():
        if request.method == 'POST':
            material = Material(
                nombre_material=request.form['nombre_material'],
                descripcion=request.form['descripcion'],
                categoria=request.form['categoria'],
                subcategoria=request.form.get('subcategoria', ''),

                precio_unitario=float(request.form.get('precio_unitario') or 0),
                precio_compra=float(request.form.get('precio_compra') or 0),
                unidad_medida=request.form['unidad_medida'],
                stock_minimo=int(request.form['stock_minimo'])
            )
            db.session.add(material)
            db.session.flush()
            
            # Crear registro de inventario inicial
            inventario = Inventario(
                id_material=material.id_material,
                cantidad=int(request.form.get('cantidad_inicial', 0)),
                ubicacion=request.form.get('ubicacion', '')
            )
            db.session.add(inventario)
            db.session.commit()
            
            flash('Material creado exitosamente', 'success')
            return redirect(url_for('materiales'))
        
        return render_template('crear_material.html')
    
    @app.route('/inventario/materiales/editar/<int:id>', methods=['GET', 'POST'])
    @login_required
    def editar_material(id):
        material = Material.query.get_or_404(id)
        
        if request.method == 'POST':
            material.nombre_material = request.form['nombre_material']
            material.descripcion = request.form['descripcion']
            material.categoria = request.form['categoria']
            material.subcategoria = request.form.get('subcategoria', '')
            material.precio_unitario = float(
                request.form.get('precio_unitario') or 0)
            material.precio_compra = float(
                request.form.get('precio_compra') or 0)
            material.unidad_medida = request.form['unidad_medida']
            material.stock_minimo = int(request.form['stock_minimo'])
            db.session.commit()
            
            flash('Material actualizado exitosamente', 'success')
            return redirect(url_for('materiales'))
        
        inventario = Inventario.query.filter_by(
            id_material=material.id_material).first()
        stock_actual = inventario.cantidad if inventario else 0
        return render_template('editar_material.html', material=material,
                               stock_actual=stock_actual)
    
    @app.route('/inventario/materiales/eliminar/<int:id>')
    @login_required
    def eliminar_material(id):
        material = Material.query.get_or_404(id)
        material.activo = False
        db.session.commit()
        flash('Material desactivado exitosamente', 'success')
        return redirect(url_for('materiales'))
    
    @app.route('/inventario/ajustar/<int:id>', methods=['GET', 'POST'])
    @login_required
    def ajustar_inventario(id):
        inventario = Inventario.query.get_or_404(id)
        
        if request.method == 'POST':
            tipo_ajuste = request.form['tipo_ajuste']
            cantidad = int(request.form['cantidad'])
            
            if tipo_ajuste == 'entrada':
                inventario.cantidad += cantidad
            elif tipo_ajuste == 'salida':
                if inventario.cantidad >= cantidad:
                    inventario.cantidad -= cantidad
                else:
                    flash('No hay suficiente stock para realizar la salida', 'error')
                    return redirect(url_for('inventario'))
            elif tipo_ajuste == 'ajuste':
                inventario.cantidad = cantidad
            
            inventario.ubicacion = request.form.get('ubicacion', inventario.ubicacion)
            inventario.fecha_actualizacion = datetime.utcnow()
            db.session.commit()
            
            flash('Inventario ajustado exitosamente', 'success')
            return redirect(url_for('inventario'))
        
        return render_template('ajustar_inventario.html', inventario=inventario)
    
    # Gestión de Facturas
    @app.route('/facturas')
    @login_required
    def facturas():
        search = request.args.get('search', '')
        estado = request.args.get('estado', '')
        
        query = Factura.query.join(Cliente)
        
        if search:
            query = query.filter(
                db.or_(
                    Cliente.nombre.contains(search),
                    Cliente.apellido.contains(search)
                )
            )
        
        if estado:
            query = query.filter(Factura.estado_pago == estado)
        
        # (Sprint 2 - PB-04) Precarga de cliente y proyecto para la plantilla
        # (facturas.html y ver_factura.html acceden a factura.cliente/proyecto).
        facturas = query.options(
            selectinload(Factura.cliente),
            selectinload(Factura.proyecto),
            selectinload(Factura.usuario),
            selectinload(Factura.detalles),
        ).order_by(Factura.fecha_factura.desc()).all()
        
        return render_template('facturas.html', facturas=facturas, search=search, estado=estado)
    
    @app.route('/facturas/crear', methods=['GET', 'POST'])
    @login_required
    def crear_factura():
        if request.method == 'POST':
            # Crear factura
            # NOTA: Se requiere id_proyecto. Por ahora, si no se envía, esto fallará.
            # Idealmente, se debe seleccionar un proyecto aprobado para facturar.
            id_proyecto = request.form.get('id_proyecto')
            
            factura = Factura(
                id_cliente=request.form['id_cliente'],
                id_proyecto=id_proyecto, # Asegurarse de enviar esto desde el formulario
                id_usuario=current_user.id_usuario,
                metodo_pago=request.form.get('metodo_pago', 'efectivo'),
                notas=request.form.get('notas', ''),
                impuesto=float(request.form.get('impuesto', 0)),
                descuento=float(request.form.get('descuento', 0)),
                total=0
            )
            db.session.add(factura)
            db.session.flush()
            
            # Procesar detalles de factura
            descripciones = request.form.getlist('descripcion[]')
            cantidades = request.form.getlist('cantidad[]')
            precios = request.form.getlist('precio[]')
            
            for i in range(len(descripciones)):
                if descripciones[i] and cantidades[i] and precios[i]:
                    cantidad = int(cantidades[i])
                    precio = float(precios[i])
                    
                    detalle = DetalleFactura(
                        id_factura=factura.id_factura,
                        id_material=None,
                        descripcion=descripciones[i],
                        cantidad=cantidad,
                        precio_unitario=precio
                    )
                    db.session.add(detalle)
            
            # Calcular total
            factura.calcular_total()
            db.session.commit()
            
            flash('Factura registrada exitosamente', 'success')
            return redirect(url_for('facturas'))
        
        clientes = Cliente.query.filter(Cliente.activo == True).all()  # noqa: E712
        # Pasar proyectos aprobados para seleccionar
        proyectos = Proyecto.query.filter_by(estado='aprobado').all()
        # Sprint 4 (PB-15): permitir crear factura precargando el cliente
        id_cliente_pre = request.args.get('cliente', type=int)
        return render_template('crear_factura.html', clientes=clientes,
                               proyectos=proyectos, id_cliente_pre=id_cliente_pre)
    
    @app.route('/facturas/ver/<int:id>')
    @login_required
    def ver_factura(id):
        factura = Factura.query.get_or_404(id)
        return render_template('ver_factura.html', factura=factura)
    
    @app.route('/facturas/eliminar/<int:id>')
    @login_required
    def eliminar_factura(id):
        factura = Factura.query.get_or_404(id)
        
        # Cancelar factura
        factura.estado_pago = 'cancelada'
        db.session.commit()
        flash('Factura cancelada exitosamente', 'success')
        return redirect(url_for('facturas'))
    
    @app.route('/facturas/imprimir/<int:id>')
    @login_required
    def imprimir_factura(id):
        factura = Factura.query.get_or_404(id)
        
        # Crear PDF de factura
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font('Arial', 'B', 16)
        
        # Encabezado
        pdf.cell(0, 10, 'ASPLOT CENTER', 0, 1, 'C')
        pdf.set_font('Arial', '', 10)
        pdf.cell(0, 5, 'Factura de Venta', 0, 1, 'C')
        pdf.ln(5)
        
        # Información de la factura
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(40, 6, 'Factura No:', 0, 0)
        pdf.set_font('Arial', '', 10)
        pdf.cell(60, 6, f'{factura.id_factura:06d}', 0, 0)
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(30, 6, 'Fecha:', 0, 0)
        pdf.set_font('Arial', '', 10)
        pdf.cell(0, 6, factura.fecha_factura.strftime('%Y-%m-%d %H:%M'), 0, 1)
        
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(40, 6, 'Cliente:', 0, 0)
        pdf.set_font('Arial', '', 10)
        pdf.cell(0, 6, factura.cliente.nombre_completo, 0, 1)
        
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(40, 6, 'Atendido por:', 0, 0)
        pdf.set_font('Arial', '', 10)
        pdf.cell(0, 6, factura.usuario.nombre_usuario, 0, 1)
        pdf.ln(5)
        
        # Tabla de detalles
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(80, 8, 'Descripcion', 1, 0, 'C')
        pdf.cell(30, 8, 'Cantidad', 1, 0, 'C')
        pdf.cell(30, 8, 'Precio Unit.', 1, 0, 'C')
        pdf.cell(30, 8, 'Subtotal', 1, 1, 'C')
        
        pdf.set_font('Arial', '', 9)
        for detalle in factura.detalles:
            pdf.cell(80, 6, detalle.descripcion[:40], 1, 0)
            pdf.cell(30, 6, str(detalle.cantidad), 1, 0, 'C')
            pdf.cell(30, 6, f'${detalle.precio_unitario:.2f}', 1, 0, 'R')
            pdf.cell(30, 6, f'${detalle.subtotal:.2f}', 1, 1, 'R')
        
        # Totales
        pdf.ln(3)
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(140, 6, 'Subtotal:', 0, 0, 'R')
        pdf.cell(30, 6, f'${factura.subtotal:.2f}', 0, 1, 'R')
        
        if factura.impuesto > 0:
            pdf.cell(140, 6, 'Impuesto:', 0, 0, 'R')
            pdf.cell(30, 6, f'${factura.impuesto:.2f}', 0, 1, 'R')
        
        if factura.descuento > 0:
            pdf.cell(140, 6, 'Descuento:', 0, 0, 'R')
            pdf.cell(30, 6, f'-${factura.descuento:.2f}', 0, 1, 'R')
        
        pdf.set_font('Arial', 'B', 12)
        pdf.cell(140, 8, 'TOTAL:', 0, 0, 'R')
        pdf.cell(30, 8, f'${factura.total:.2f}', 0, 1, 'R')
        
        # Generar respuesta
        output = io.BytesIO()
        pdf.output(output)
        output.seek(0)
        
        return send_file(
            output,
            as_attachment=True,
            download_name=f'factura_{factura.id_factura:06d}.pdf',
            mimetype='application/pdf'
        )
    
    # Gestión de Reportes
    @app.route('/reportes')
    @login_required
    @cachear_ruta(ttl=120)  # Sprint 3 - PB-06: caché 120 s por usuario
    def reportes():
        return render_template('reportes.html')

    # =============================================================================
    # COPILOT ADMINISTRATIVO NL -> SQL (Sprint 7 - PB-12, solo admin)
    # =============================================================================

    _motor_copilot = [None]  # cache perezoso del motor de solo lectura

    def _ejecutar_consulta_copilot(sql, params):
        """
        Ejecuta un SELECT ya validado por copilot.validar_sql y devuelve
        (columnas, filas). Usa COPILOT_DATABASE_URL (usuario de solo lectura)
        si esta configurada; si no, la conexion principal de la aplicacion.
        """
        from sqlalchemy import text, create_engine
        max_filas = app.config.get('COPILOT_MAX_FILAS') or 200
        if (app.config.get('COPILOT_DATABASE_URL')
                and _motor_copilot[0] is None):
            _motor_copilot[0] = create_engine(
                app.config['COPILOT_DATABASE_URL'], pool_pre_ping=True)
        if _motor_copilot[0] is not None:
            with _motor_copilot[0].connect() as conexion:
                resultado = conexion.execute(text(sql), params or {})
                columnas = list(resultado.keys())
                filas = resultado.fetchmany(max_filas)
                return columnas, [list(fila) for fila in filas]
        resultado = db.session.execute(text(sql), params or {})
        columnas = list(resultado.keys())
        filas = resultado.fetchmany(max_filas)
        return columnas, [list(fila) for fila in filas]

    @app.route('/copilot', methods=['GET', 'POST'])
    @login_required
    def copilot():
        """
        Copilot administrativo (PB-12): traduce preguntas en lenguaje
        natural a consultas SQL de solo lectura. Solo administradores.
        """
        # El copilot expone metricas financieras: exclusivo del admin
        if not current_user.es_admin:
            flash('El copilot solo está disponible para el administrador.',
                  'error')
            return redirect(url_for('dashboard'))

        resultado = None
        if request.method == 'POST':
            pregunta = (request.form.get('pregunta') or '').strip()
            resultado = copilot_modulo.responder(
                pregunta, _ejecutar_consulta_copilot, app.config)
            # Auditoria: cada consulta queda en el log de la aplicacion
            app.logger.info(
                'COPILOT usuario=%s fuente=%s filas=%d pregunta=%r sql=%r',
                current_user.nombre_usuario,
                resultado.get('fuente') or '-',
                len(resultado.get('filas') or []),
                pregunta, resultado.get('sql') or '')

        plantillas = [{'id': p['id'], 'etiqueta': p['etiqueta'],
                       'ejemplo': p['ejemplo']}
                      for p in copilot_modulo.PLANTILLAS]
        return render_template(
            'copilot.html',
            resultado=resultado,
            plantillas=plantillas,
            ia_configurada=bool(app.config.get('COPILOT_API_KEY')))
    
    class ReportePDF(FPDF):
        """PDF de reportes con pie de pagina institucional."""

        def footer(self):
            self.set_y(-15)
            self.set_font('Arial', 'I', 8)
            self.set_text_color(100, 116, 139)
            self.cell(0, 10, 'ASPLOT CENTER  ·  Página %d' % self.page_no(),
                      0, 0, 'C')

    def _membrete_reporte(pdf, titulo, periodo):
        """Encabezado comun: nombre, lema, linea, titulo y fecha."""
        pdf.set_font('Arial', 'B', 16)
        pdf.set_text_color(29, 78, 216)
        pdf.cell(0, 8, 'ASPLOT CENTER', 0, 1, 'C')
        pdf.set_font('Arial', '', 9)
        pdf.set_text_color(100, 116, 139)
        pdf.cell(0, 5, 'Servicios de ingeniería y planos', 0, 1, 'C')
        pdf.set_draw_color(29, 78, 216)
        pdf.set_line_width(0.6)
        y = pdf.get_y() + 1
        pdf.line(10, y, pdf.w - 10, y)
        pdf.ln(4)
        pdf.set_font('Arial', 'B', 13)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(0, 8, titulo, 0, 1, 'C')
        pdf.set_font('Arial', '', 9)
        pdf.set_text_color(100, 116, 139)
        pdf.cell(0, 5, 'Generado el %s  ·  Periodo: %s' % (
            datetime.now().strftime('%d/%m/%Y %H:%M'), periodo), 0, 1, 'C')
        pdf.ln(5)
        pdf.set_text_color(15, 23, 42)

    @app.route('/reportes/generar', methods=['POST'])
    @login_required
    def generar_reporte():
        tipo_reporte = request.form['tipo_reporte']
        periodo = request.form['periodo']
        
        # Crear PDF
        pdf = ReportePDF()
        pdf.add_page()
        
        if tipo_reporte == 'clientes':
            _membrete_reporte(pdf, 'Reporte de Clientes', periodo)
            
            pdf.set_font('Arial', 'B', 12)
            pdf.cell(40, 10, 'Nombre', 1, 0, 'C')
            pdf.cell(60, 10, 'Email', 1, 0, 'C')
            pdf.cell(40, 10, 'Teléfono', 1, 0, 'C')
            pdf.cell(50, 10, 'Dirección', 1, 1, 'C')
            
            pdf.set_font('Arial', '', 10)
            clientes = Cliente.query.all()
            for cliente in clientes:
                pdf.cell(40, 10, cliente.nombre_completo, 1, 0)
                pdf.cell(60, 10, cliente.email, 1, 0)
                pdf.cell(40, 10, cliente.telefono, 1, 0)
                pdf.cell(50, 10, cliente.direccion[:45], 1, 1)
        
        elif tipo_reporte == 'proyectos':
            _membrete_reporte(pdf, 'Reporte de Proyectos', periodo)
            
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(50, 8, 'Proyecto', 1, 0, 'C')
            pdf.cell(42, 8, 'Cliente', 1, 0, 'C')
            pdf.cell(26, 8, 'Estado', 1, 0, 'C')
            pdf.cell(26, 8, 'Inicio', 1, 0, 'C')
            pdf.cell(26, 8, 'Fin', 1, 1, 'C')
            
            pdf.set_font('Arial', '', 9)
            proyectos = Proyecto.query.join(Cliente).all()
            for proyecto in proyectos:
                pdf.cell(50, 7, proyecto.nombre_proyecto[:26], 1, 0)
                pdf.cell(42, 7, proyecto.cliente.nombre_completo[:22], 1, 0)
                pdf.cell(26, 7, proyecto.estado.title()[:12], 1, 0, 'C')
                inicio = (proyecto.fecha_inicio.strftime('%d/%m/%Y')
                          if proyecto.fecha_inicio else '-')
                fin = (proyecto.fecha_fin.strftime('%d/%m/%Y')
                       if proyecto.fecha_fin else '-')
                pdf.cell(26, 7, inicio, 1, 0, 'C')
                pdf.cell(26, 7, fin, 1, 1, 'C')
        
        elif tipo_reporte == 'planos':
            _membrete_reporte(pdf, 'Reporte de Planos', periodo)
            
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(50, 8, 'Nombre Plano', 1, 0, 'C')
            pdf.cell(40, 8, 'Proyecto', 1, 0, 'C')
            pdf.cell(30, 8, 'Tipo', 1, 0, 'C')
            pdf.cell(35, 8, 'Cliente', 1, 0, 'C')
            pdf.cell(35, 8, 'Fecha', 1, 1, 'C')
            
            pdf.set_font('Arial', '', 8)
            planos = Plano.query.join(Proyecto).join(Cliente).join(TipoPlano).all()
            for plano in planos:
                pdf.cell(50, 6, plano.nombre_plano[:25], 1, 0)
                pdf.cell(40, 6, plano.proyecto.nombre_proyecto[:20], 1, 0)
                pdf.cell(30, 6, plano.tipo_plano.nombre_tipo[:15], 1, 0)
                pdf.cell(35, 6, plano.proyecto.cliente.nombre_completo[:18], 1, 0)
                pdf.cell(35, 6, plano.fecha_subida.strftime('%Y-%m-%d'), 1, 1, 'C')
        
        elif tipo_reporte == 'planos_proyecto':
            id_proyecto = request.form.get('id_proyecto')
            proyecto = Proyecto.query.get(id_proyecto)
            
            _membrete_reporte(
                pdf, 'Planos del proyecto: %s' % proyecto.nombre_proyecto,
                periodo)
            
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(40, 6, 'Cliente:', 0, 0)
            pdf.set_font('Arial', '', 10)
            pdf.cell(0, 6, proyecto.cliente.nombre_completo, 0, 1)
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(40, 6, 'Estado:', 0, 0)
            pdf.set_font('Arial', '', 10)
            pdf.cell(0, 6, proyecto.estado.title(), 0, 1)
            pdf.ln(5)
            
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(70, 8, 'Nombre Plano', 1, 0, 'C')
            pdf.cell(40, 8, 'Tipo', 1, 0, 'C')
            pdf.cell(40, 8, 'Usuario', 1, 0, 'C')
            pdf.cell(40, 8, 'Fecha Subida', 1, 1, 'C')
            
            pdf.set_font('Arial', '', 9)
            planos = Plano.query.filter_by(id_proyecto=id_proyecto).all()
            for plano in planos:
                pdf.cell(70, 6, plano.nombre_plano[:35], 1, 0)
                pdf.cell(40, 6, plano.tipo_plano.nombre_tipo, 1, 0)
                pdf.cell(40, 6, plano.usuario.nombre_usuario, 1, 0)
                pdf.cell(40, 6, plano.fecha_subida.strftime('%Y-%m-%d'), 1, 1, 'C')
            
            pdf.ln(5)
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(0, 6, f'Total de planos: {len(planos)}', 0, 1)
        
        elif tipo_reporte == 'stock_bajo':
            _membrete_reporte(pdf, 'Reporte de Stock Bajo', periodo)
            
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(60, 8, 'Material', 1, 0, 'C')
            pdf.cell(30, 8, 'Cantidad', 1, 0, 'C')
            pdf.cell(30, 8, 'Stock Min.', 1, 0, 'C')
            pdf.cell(40, 8, 'Ubicación', 1, 1, 'C')
            
            pdf.set_font('Arial', '', 9)
            inventarios = Inventario.query.join(Material).filter(
                Material.activo == True,
                Inventario.cantidad <= Material.stock_minimo
            ).all()
            
            for inventario in inventarios:
                pdf.cell(60, 6, inventario.material.nombre_material[:30], 1, 0)
                pdf.cell(30, 6, str(inventario.cantidad), 1, 0, 'C')
                pdf.cell(30, 6, str(inventario.material.stock_minimo), 1, 0, 'C')
                pdf.cell(40, 6, (inventario.ubicacion or 'N/A')[:20], 1, 1)
        
        # Generar respuesta
        output = io.BytesIO()
        pdf.output(output)
        output.seek(0)
        
        return send_file(
            output,
            as_attachment=True,
            download_name=f'reporte_{tipo_reporte}_{datetime.now().strftime("%Y%m%d")}.pdf',
            mimetype='application/pdf'
        )
    
    # Gestión de Usuarios
    @app.route('/usuarios')
    @login_required
    def usuarios():
        if not current_user.es_admin:
            flash('No tienes permisos para acceder a esta sección', 'error')
            return redirect(url_for('dashboard'))
        
        search = request.args.get('search', '')
        rol = request.args.get('rol', '')
        
        query = Usuario.query.filter(Usuario.activo == True)
        
        if search:
            query = query.filter(
                db.or_(
                    Usuario.nombre_usuario.contains(search),
                    Usuario.email.contains(search),
                    Usuario.nombre_completo.contains(search)
                )
            )
        
        if rol:
            query = query.filter(Usuario.rol == rol)
        
        usuarios = query.all()
        
        return render_template('usuarios.html', usuarios=usuarios, search=search, rol=rol)
    
    @app.route('/usuarios/crear', methods=['GET', 'POST'])
    @login_required
    def crear_usuario():
        if not current_user.es_admin:
            flash('No tienes permisos para acceder a esta sección', 'error')
            return redirect(url_for('dashboard'))
        
        if request.method == 'POST':
            # Verificar si el usuario ya existe
            if Usuario.query.filter_by(email=request.form['email']).first():
                flash('El email ya está registrado', 'error')
                return redirect(url_for('crear_usuario'))
            
            if Usuario.query.filter_by(nombre_usuario=request.form['nombre_usuario']).first():
                flash('El nombre de usuario ya está en uso', 'error')
                return redirect(url_for('crear_usuario'))
            
            telefono_ok, telefono, telefono_error = telefonos.validar_telefono(
                request.form.get('telefono', ''), obligatorio=False)
            if not telefono_ok:
                flash('Teléfono inválido: %s' % telefono_error, 'error')
                return redirect(url_for('crear_usuario'))
            
            usuario = Usuario(
                nombre_usuario=request.form['nombre_usuario'],
                email=request.form['email'],
                rol=request.form['rol'],
                nombre_completo=request.form.get('nombre_completo', ''),
                telefono=telefono,
                direccion=request.form.get('direccion', ''),
                activo=True
            )
            usuario.set_password(request.form['password'])
            db.session.add(usuario)
            db.session.commit()
            
            flash('Usuario creado exitosamente', 'success')
            return redirect(url_for('usuarios'))
        
        return render_template('crear_usuario.html')
    
    @app.route('/usuarios/editar/<int:id>', methods=['GET', 'POST'])
    @login_required
    def editar_usuario(id):
        if not current_user.es_admin:
            flash('No tienes permisos para acceder a esta sección', 'error')
            return redirect(url_for('dashboard'))
        
        usuario = Usuario.query.get_or_404(id)
        
        if request.method == 'POST':
            # Verificar email único
            email_existente = Usuario.query.filter(
                Usuario.email == request.form['email'],
                Usuario.id_usuario != id
            ).first()
            if email_existente:
                flash('El email ya está registrado', 'error')
                return redirect(url_for('editar_usuario', id=id))
            
            usuario.nombre_usuario = request.form['nombre_usuario']
            usuario.email = request.form['email']
            usuario.rol = request.form['rol']
            usuario.nombre_completo = request.form.get('nombre_completo', '')
            telefono_ok, telefono, telefono_error = telefonos.validar_telefono(
                request.form.get('telefono', ''), obligatorio=False)
            if not telefono_ok:
                flash('Teléfono inválido: %s' % telefono_error, 'error')
                return redirect(url_for('editar_usuario', id=id))
            usuario.telefono = telefono
            usuario.direccion = request.form.get('direccion', '')
            
            if request.form.get('password'):
                usuario.set_password(request.form['password'])
            
            db.session.commit()
            flash('Usuario actualizado exitosamente', 'success')
            return redirect(url_for('usuarios'))
        
        return render_template('editar_usuario.html', usuario=usuario)
    
    @app.route('/usuarios/eliminar/<int:id>')
    @login_required
    def eliminar_usuario(id):
        if not current_user.es_administrador:
            flash('No tienes permisos para acceder a esta sección', 'error')
            return redirect(url_for('dashboard'))
        
        if id == current_user.id_usuario:
            flash('No puedes eliminar tu propio usuario', 'error')
            return redirect(url_for('usuarios'))
        
        usuario = Usuario.query.get_or_404(id)
        usuario.activo = False
        db.session.commit()
        flash('Usuario desactivado exitosamente', 'success')
        return redirect(url_for('usuarios'))
    
    # Configuración
    @app.route('/configuracion')
    @login_required
    def configuracion():
        return render_template('configuracion.html', usuario=current_user)
    
    @app.route('/configuracion/actualizar', methods=['POST'])
    @login_required
    def actualizar_configuracion():
        usuario = current_user
        telefono_ok, telefono, telefono_error = telefonos.validar_telefono(
            request.form.get('telefono', ''), obligatorio=False)
        if not telefono_ok:
            flash('Teléfono inválido: %s' % telefono_error, 'error')
            return redirect(url_for('configuracion'))
        usuario.nombre_usuario = request.form['nombre_usuario']
        usuario.email = request.form['email']
        usuario.nombre_completo = request.form.get('nombre_completo', '')
        usuario.telefono = telefono
        usuario.direccion = request.form.get('direccion', '')
        
        if request.form.get('password'):
            usuario.set_password(request.form['password'])
        
        db.session.commit()
        flash('Configuración actualizada exitosamente', 'success')
        return redirect(url_for('configuracion'))
    
    # Funciones auxiliares
    def allowed_file(filename):
        return '.' in filename and \
               filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']
    
    # =========================================================================
    # Sprint 3 (PB-07) - Cabeceras HTTP de caché para archivos estáticos
    # Los CSS/JS/imágenes tienen nombre estable: se cachean 7 días en el
    # navegador. Los HTML siempre se revalidan (son dinámicos).
    # =========================================================================
    @app.after_request
    def cabeceras_caché(respuesta):
        if request.path.startswith('/static/'):
            # 7 días = 604800 s; los planos subidos NO se cachean (son datos vivos)
            if '/uploads/' not in request.path:
                respuesta.headers['Cache-Control'] = 'public, max-age=604800'
            else:
                respuesta.headers['Cache-Control'] = 'no-cache'
        elif request.path.endswith(('.html', '/')) or request.path == '':
            respuesta.headers['Cache-Control'] = 'no-cache'
        return respuesta
    
    # Compresión gzip de respuestas de texto (PB-07)
    # Se envuelve la capa WSGI interna (no el objeto Flask) para conservar
    # la API de Flask: app.run(), app.test_client(), etc.
    app.wsgi_app = CompresionGzip(app.wsgi_app)
    
    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)

