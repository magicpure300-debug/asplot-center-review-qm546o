# ASPLOT CENTER — Sprint 9: correcciones de calidad

> **Origen:** observaciones del usuario sobre el funcionamiento real del
> sistema (audio, dic-2026). Se corrigieron los fallos reportados y se
> auditó el CRUD de todos los módulos.

---

## Correcciones aplicadas

| # | Observación | Qué se hizo |
|---|---|---|
| 1 | Materiales: «cuando vamos a editar no nos permite» | `editar_material.html` estaba **vacío**. Se creó el formulario completo (datos, precios, stock) y se conectó con la ruta. |
| 2 | Crear material no pedía precios | El formulario y la ruta ahora piden **precio de venta y de compra**; ya no se guardan en cero. |
| 3 | Cotización: «me dice que suba el plano pero no hay dónde» | El formulario de cotización ahora tiene **«Plano del proyecto»** con carga de archivo cuando el proyecto no tiene ninguno, y muestra el adjunto cuando ya existe. |
| 4 | Solicitud sin plano | El plano es **obligatorio** en `/solicitud` (servidor y navegador). Si falta, responde 400 con el motivo y no crea el proyecto. |
| 5 | Cliente con números en el apellido | Nueva validación `validacion_texto.py`: solo letras, espacios, apóstrofos y guiones; se aplica en registro, clientes (crear/editar) y solicitud. Se añadieron avisos «Solo letras y espacios». |
| 6 | Reportes sin membrete | Los PDF de reportes llevan **ASPLOT CENTER**, lema, línea, título, fecha/periodo y pie con número de página. |
| 7 | Copilot: «Ver SQL ejecutado» resultaba raro | Se movió al final como **«Detalle técnico (consulta SQL)»**, discreto y desplegable. |
| 8 | Planos: «no aparecen» al ver/descargar | Las rutas resolvían la carpeta respecto al directorio de trabajo. Ahora usan una **ruta absoluta bajo la raíz de la app** (ver, descargar, detalle, subir y adjuntos de solicitud). |
| 9 | Eliminaciones físicas | Clientes y planos pasan a **eliminación lógica** (`activo = False`); materiales y usuarios ya lo eran. Se conserva el historial y los archivos. |
| 10 | Planos sin «modificar» | Nueva pantalla **Editar plano** (nombre y tipo), con enlaces en el listado y en el detalle. |
| 11 | Proyectos sin «eliminar» | Botón **Eliminar proyecto** (listado y detalle) que lo deja en estado **rechazado** conservando planos, facturas e historial, con confirmación. |

## Migración de base de datos

La eliminación lógica añade `activo` a `clientes` y `planos`:

- SQLite (demo/PC): `python migracion/010_activo_cliente_plano.py`
- MySQL: `migracion/010_activo_cliente_plano.sql`

## Auditoría CRUD

| Módulo | Registrar | Consultar | Modificar | Eliminar |
|---|---|---|---|---|
| Clientes | Sí | Sí | Sí | **Lógica** (nuevo) |
| Materiales | Sí | Sí | **Sí** (arreglado) | Lógica |
| Inventario | Se crea con el material | Sí | Ajustes de entrada/salida | No aplica |
| Proyectos | Sí (solicitud) | Sí | Cotizar, estado, fechas | **Lógica** (estado «rechazado», nuevo) |
| Planos | Sí | Sí | **Sí** (nuevo) | **Lógica** (nuevo) |
| Facturas | Sí | Sí | No se edita tras emitir | Lógica (cancelar) |
| Usuarios | Sí | Sí | Sí | Lógica (desactivar) |
| Reportes | — | Sí | — | — (solo lectura) |
| Copilot | — | Sí | — | — (solo lectura) |

## Pruebas

`tests/test_sprint9.py`: **51 comprobaciones en verde**.

- Materiales: crear con precios, editar (el formulario ya no está vacío),
  desactivar y ocultar del listado.
- Clientes: rechazo de apellidos con números, aceptación de acentos,
  eliminación lógica y desaparición del listado.
- Solicitud: sin plano → 400; con plano → se crea y el archivo existe.
- Cotización: el formulario ofrece el archivo y lo guarda al cotizar.
- Planos: ver/descargar PDF, editar nombre, desactivar y conservar archivo.
- Reportes: PDF con membrete y reporte de proyectos completo.
- Copilot: «Detalle técnico» en lugar de «Ver SQL ejecutado».

Regresión: suites de Sprints 5, 6, 7, 8 y smoke de diseño en verde.

## Limitaciones que quedan (declaradas)

- **Proyectos**: la eliminación es lógica (estado «rechazado»); no se borra
  la fila para no perder facturas ni planos asociados.
- **Facturas** no se editan después de emitidas (integridad contable); se
  cancelan.
- **Inventario** no se crea ni se borra por separado: nace con el material y
  se ajusta con entradas/salidas.
- Los datos históricos con teléfonos inválidos no se migran; al editarlos se
  exige corregirlos.
