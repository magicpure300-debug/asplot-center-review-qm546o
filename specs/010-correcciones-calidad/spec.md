# Especificación — Correcciones de calidad (Sprint 9)

> **Origen:** observaciones del usuario tras usar el sistema (audio,
> dic-2026). El objetivo es que los módulos hagan las operaciones básicas y
> que los datos sean consistentes.

## Problemas reportados

1. Materiales: no se puede editar.
2. No está claro que todos los módulos hagan registrar, consultar, modificar
   y eliminar (con eliminación lógica).
3. Cotización: el sistema pide el plano pero no hay dónde subirlo; además se
   pudo crear una solicitud sin plano.
4. Clientes: el apellido acepta números; faltan avisos de formato.
5. Reportes: el PDF no tiene membrete.
6. Copilot: «Ver SQL ejecutado» se ve raro.
7. Planos: al ver/descargar, el archivo no aparece.

## Criterios de aceptación

- [ ] CA1. El formulario de edición de material carga con sus datos y guarda
      cambios, incluidos los precios.
- [ ] CA2. Clientes, materiales, usuarios y planos se eliminan de forma
      lógica; el historial y los archivos se conservan.
- [ ] CA3. La solicitud pública exige un plano y lo guarda.
- [ ] CA4. La cotización permite adjuntar el plano si el proyecto no lo trae.
- [ ] CA5. Nombre y apellido aceptan solo letras, espacios, apóstrofos y
      guiones; los formularios lo avisan.
- [ ] CA6. Los reportes PDF llevan membrete institucional y pie de página.
- [ ] CA7. El SQL del copilot se presenta como detalle técnico secundario.
- [ ] CA8. Ver, descargar y editar planos funcionan desde cualquier directorio
      de trabajo del servidor.
- [ ] CA9. Suites 5–9 y smoke de diseño en verde.

## Fuera de alcance

- Borrado de proyectos con historial (se usa el estado «rechazado»).
- Edición de facturas emitidas (se cancelan).
- Verificación por SMS de teléfonos.
