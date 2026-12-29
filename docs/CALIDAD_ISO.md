# ASPLOT CENTER — Alineación con estándares de calidad ISO

> Este documento **no declara una certificación**. Describe cómo el proyecto
> aplica prácticas alineadas con normas ISO de calidad de producto y de
> proceso, y dónde está la evidencia en el repositorio.

---

## 1. Normas de referencia

| Norma | Qué aporta al proyecto | Cómo se aplica aquí |
|---|---|---|
| **ISO/IEC 25010** (calidad de producto) | Modelo de 8 características de calidad del software | Cada característica se relaciona con evidencia verificable (§2) |
| **ISO/IEC 25040** (evaluación de la calidad) | Marco de evaluación | Pruebas automatizadas y ensayo de la demo como medición |
| **ISO/IEC 29110** (ciclo de vida para organizaciones pequeñas) | Proceso de desarrollo ligero | Metodología **SDD**: spec → plan → tareas → código → validación |
| **ISO 9001** (gestión de la calidad) | Control de documentos, trazabilidad, mejora | Repositorio versionado, `GUIA_REVISION.md`, registro de cambios y acciones correctivas (Sprint 9) |
| **ISO/IEC 27001** (seguridad de la información) | Buenas prácticas de seguridad | RBAC, validación de entradas, solo lectura en el copilot, secretos fuera del código |

---

## 2. Mapa ISO/IEC 25010 → evidencia

| Característica | Qué hace el sistema | Evidencia |
|---|---|---|
| **Idoneidad funcional** | Solicitudes en línea, cotización automática (PDF/DXF), inventario predictivo, calidad de planos, copilot NL→SQL, facturación y reportes | `specs/005`–`specs/010`, `docs/SPRINT_5.md`–`SPRINT_9.md`, 231 comprobaciones en `tests/` |
| **Eficiencia** | Índices y carga anticipada contra N+1 (Sprint 2), caché por ruta (Sprint 3), compresión gzip, cálculo de área sin librerías nativas | `docs/SPRINT_2.md`, `docs/SPRINT_3.md`, `cachear.py` |
| **Compatibilidad** | Mismo código en Windows, servidor casero Termux/Android y MySQL de producción; PDF/DXF/DWG/JPG/PNG | `docs/ENTREGA.md`, `scripts/`, `migracion/` |
| **Usabilidad** | Interfaz «blueprint», avisos en vivo (teléfono, nombres), mensajes de error claros, ayuda de formato en formularios | `docs/DISENO.md`, `static/js/telefono.js`, `GUION_DEFENSA.md` |
| **Fiabilidad** | El copilot nunca devuelve 500 (cae a plantilla); validaciones en servidor; eliminación lógica que conserva historial | `copilot.py`, `docs/SPRINT_7.md`, `docs/SPRINT_9.md` |
| **Seguridad** | RBAC por rol, validación de teléfonos/nombres, catálogo cerrado de tablas sin `usuarios`, SQL de solo lectura con `LIMIT`, secretos en entorno | `docs/SPRINT_7.md`, `docs/SPRINT_8.md`, `.env.example` |
| **Mantenibilidad** | Módulos separados por dominio, SDD, pruebas por sprint, documentación viva | `copilot.py`, `cotizador_auto.py`, `validacion_telefono.py`, `tests/` |
| **Portabilidad** | Python puro + `urllib`; SQLite para demo y MySQL para producción; despliegue reproducible | `requirements.txt`, `config.py`, `docs/ENTREGA.md` |

---

## 3. Gestión de la calidad (enfoque ISO 9001)

| Práctica | Implementación |
|---|---|
| **Control de documentos** | Documentos en `docs/` con versión ligada a cada sprint; `GUIA_REVISION.md` relaciona sprint, commit y evidencia. |
| **Trazabilidad** | Cada requisito del backlog (`docs/BACKLOG_IA.md`) → spec → tareas → código → prueba → commit. |
| **Control de cambios** | Ramas `develop` (trabajo) y `main` (producción); commits atómicos con mensaje descriptivo; espejo público `review`. |
| **Verificación y validación** | 231 comprobaciones automatizadas + 24 del smoke de diseño + ensayo de demo de 14 pasos. |
| **Acciones correctivas** | Observaciones del usuario y del ERS registradas como sprints 8 y 9 con causa raíz y corrección (`docs/SPRINT_9.md`). |
| **Mejora continua** | Backlog priorizado (`docs/BACKLOG_IA.md`, v2) y limitaciones declaradas en cada sprint. |
| **Respaldo de la información** | Repositorio en `origin` + espejo `review`; respaldo ZIP con código, documentación y anexo; copia de la base de demostración. |
| **Control de accesos** | `main` solo para producción; credenciales de demostración fuera del repositorio; `.env.example` sin secretos. |

---

## 4. Cómo se evalúa (ISO/IEC 25040)

1. **Medición objetiva:** pruebas automatizadas y ensayo de demo con tiempos
   registrados (`scripts/ensayo_demo.py`).
2. **Criterio de aceptación:** 0 fallos en las suites y 14/14 pasos del
   ensayo.
3. **Evidencia:** salida de las pruebas y este documento forman parte del
   respaldo entregable.
4. **Revisión:** cualquier cambio futuro entra por `develop` con su spec y
   prueba antes de tocarse en el servidor.

---

## 5. Límites

- No existe auditoría externa ni certificación ISO: es una **alineación
  metodológica**.
- La protección de datos personales (LOPCYMAT u otra normativa local) queda
  fuera del alcance académico; las credenciales se manejan por variables de
  entorno.
- La evaluación de usabilidad con usuarios reales no se realizó; se sustituye
  por la heurística del rediseño y la revisión del usuario.
