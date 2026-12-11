# Plan técnico — Correcciones de calidad (Sprint 9)

## Cambios por componente

| Componente | Cambio |
|---|---|
| `templates/editar_material.html` | Se crea (estaba vacío) con datos, precios y stock. |
| `templates/crear_material.html` + `app.py` | Campos y lectura de precio de venta/compra. |
| `validacion_texto.py` | `validar_nombre()`: letras, espacios, apóstrofos y guiones. |
| `app.py` (registro, clientes, solicitud) | Validación y normalización de nombres. |
| `app.py` (`solicitud_publica`) | El adjunto es obligatorio; error si falta. |
| `app.py` (`aprobar_proyecto`) | Carga opcional del plano desde la cotización. |
| `app.py` (planos) | `_ruta_archivo_plano()` resuelve bajo `app.root_path`; subida y adjuntos también. |
| `app.py` (reportes) | `ReportePDF` con pie y `_membrete_reporte()`; se corrige el reporte de proyectos. |
| `templates/copilot.html` + CSS | SQL al final como «Detalle técnico». |
| `models.py` | `activo` en `Cliente` y `Plano`. |
| `migracion/010…` | ALTER TABLE para SQLite y MySQL. |
| `app.py` (eliminar cliente/plano) | Eliminación lógica. |
| `app.py` + `templates/editar_plano.html` | Edición de nombre y tipo de plano. |

## Decisiones

| Decisión | Motivo |
|---|---|
| Eliminación lógica con `activo` | Conserva historial, facturas y archivos; el profesor lo pidió explícitamente. |
| Plano obligatorio en la solicitud | Sin plano no se puede cotizar; evita proyectos incompletos. |
| Carga del plano también al cotizar | Rescata solicitudes antiguas o creadas antes de la regla. |
| Validar nombres solo con letras | Evita datos basura sin impedir acentos, ñ, apóstrofos ni guiones. |
| Membrete y pie en los reportes | Coherencia con la factura y presentación profesional. |
| SQL como detalle técnico | Transparencia sin ruido visual para el usuario. |

## Riesgos

- **Datos existentes:** la migración debe ejecutarse antes de desplegar; sin
  la columna, las consultas fallan.
- **Clientes inactivos:** se excluyen de listados y del selector de facturas;
  si vuelven a solicitar, se reactivan por email.
- **Reportes históricos:** incluyen clientes inactivos a propósito.

## Verificación

`tests/test_sprint9.py` (46 comprobaciones) + regresión de Sprints 5–8 y
smoke de diseño.
