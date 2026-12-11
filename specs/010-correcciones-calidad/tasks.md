# Tareas — Correcciones de calidad (Sprint 9)

- [x] **T1. Materiales**
  - Crear `editar_material.html`, precios en crear/editar.
  - Hecho: crear con precios, editar y desactivar verificados.

- [x] **T2. Nombres**
  - `validacion_texto.py` + aplicación en registro, clientes y solicitud,
    con avisos en los formularios.
  - Hecho: rechaza números; acepta acentos y guiones.

- [x] **T3. Planos**
  - Ruta absoluta bajo la app, edición de metadatos y eliminación lógica.
  - Hecho: ver/descargar/detalle/editar funcionan.

- [x] **T4. Solicitud y cotización**
  - Plano obligatorio en `/solicitud`; carga del plano al cotizar.
  - Hecho: sin plano no se crea; con plano se guarda y cotiza.

- [x] **T5. Reportes**
  - Membrete, pie y corrección del reporte de proyectos.
  - Hecho: PDF con ASPLOT CENTER y datos completos.

- [x] **T6. Copilot**
  - SQL como «Detalle técnico» al final del resultado.
  - Hecho: ya no aparece «Ver SQL ejecutado» arriba.

- [x] **T7. Eliminaciones lógicas y migración**
  - `activo` en clientes y planos + scripts SQLite/MySQL.
  - Hecho: desactivar conserva historial y archivos.

- [x] **T8. Pruebas, documentación y despliegue**
  - `tests/test_sprint9.py` (51), `docs/SPRINT_9.md`, specs 010,
    migración en el G60, suite y ensayo en el teléfono.
