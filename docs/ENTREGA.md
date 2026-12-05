# Entrega — ASPLOT CENTER

> Documento de cierre del proyecto. Resume qué se entrega, dónde está y cómo
> revisarlo. Para el detalle técnico de cada sprint, ver `GUIA_REVISION.md`.

---

## 1. Qué es

Sistema web para una empresa de impresión de planos: solicitud en línea,
cotización (con cubicación automática de PDF/DXF), producción, facturación,
inventario y reportes. Sobre esa base se añadieron cuatro agentes de IA
deterministas (PB-10 a PB-13), con el LLM como capa opcional.

## 2. Dónde está

| Elemento | Ubicación |
|---|---|
| Código fuente | Repositorio privado `magicpure300-debug/asplot-center`, rama `develop` |
| Espejo de revisión (público) | `github.com/magicpure300-debug/asplot-center-review-qm546o`, rama `develop` |
| Documentación SDD | `specs/001-…` a `specs/009-…` |
| Documentación por sprint | `docs/SPRINT_2.md` … `docs/SPRINT_8.md` |
| Evidencias de IA | `docs/ANEXO_IA.md` y `ANEXO_IA_ASPLOT.docx` |
| Capturas | `docs/capturas/` (7 imágenes) |
| Guion de defensa | `docs/GUION_DEFENSA.md` |
| Pruebas | `tests/` |
| Demo oficial | Servidor casero G60 (Termux/Android) |
| Demo temporal | PC de desarrollo (servidor local + túnel) |

## 3. Cómo revisarlo

1. Abrir el espejo público en GitHub (no requiere cuenta) y leer
   `docs/GUIA_REVISION.md`.
2. Cada fila de la tabla enlaza el commit del sprint y el documento con
   criterios, decisiones y verificación.
3. Los artefactos SDD (`specs/00N-…/spec.md`, `plan.md`, `tasks.md`) muestran
   el orden spec → plan → tareas → código.
4. La demo se revisa con las credenciales entregadas por separado.

## 4. Evidencias de calidad

| Suite | Comprobaciones | Estado |
|---|---|---|
| `tests/test_sprint5.py` (PB-10) | 26 | verde |
| `tests/test_sprint6.py` (PB-11, PB-13) | 31 | verde |
| `tests/test_sprint7.py` (PB-12) | 63 | verde |
| `tests/test_sprint8.py` (teléfonos) | 61 | verde |
| `tests/test_telefono_js.js` | 6 casos | verde |
| `tests/test_diseno_smoke.py` | smoke | verde |
| `scripts/ensayo_demo.py` | 14 pasos | verde |

Total: **181 comprobaciones** automatizadas más el smoke de diseño y el
ensayo de la demo.

## 5. Demo

- **Oficial:** G60 en la red local, servido con nginx + gunicorn sobre
  SQLite. Arranque automático, servicios supervisados y túnel Cloudflare.
- **Temporal:** copia del proyecto en el PC con su propia base de datos y los
  planos PDF de ejemplo; se publica con un túnel Cloudflare. Sirve mientras
  el G60 esté fuera de servicio.
- **Datos de demostración:** `scripts/demo_datos.py` (idempotente) siembra
  clientes, proyectos, facturas del mes, una factura cancelada, planos por
  tipo y un material bajo mínimo.
- **Planos de ejemplo:** `scripts/capturas/generar_planos_demo.py` genera PDF
  A1, A0 y A2 para probar cubicación y calidad.

## 6. Ejecutar en local

```bash
python -m venv venv
venv\Scripts\pip install -r requirements.txt
python init_db.py                 # o dejar que la app cree la base
python app.py                     # http://127.0.0.1:5000
```

Con `ADMIN_PASSWORD` definida antes del primer arranque se crea el
administrador con esa clave. Sin variables MySQL, la aplicación usa SQLite.

## 7. Limitaciones declaradas

- El análisis de planos cubre PDF y DXF; **DWG** es v2 (formato propietario).
- La visión por computador real (OpenCV/YOLO) es v2: la v1 es un checklist
  determinista de formato, DPI, tamaño de página y legibilidad.
- El copilot sin API responde las 8 preguntas frecuentes; con API traduce
  preguntas libres y todo pasa por un validador de solo lectura.
- La validación de teléfonos comprueba formato, prefijo y código de área, no
  la titularidad de la línea por SMS.
- La demo corre en un servidor doméstico: depende de energía y red.

## 8. Pendiente fuera del alcance entregado

- Aplicar las correcciones del `ANEXO_IA` al documento ERS original (el
  `.docx` no estaba disponible en el equipo de trabajo).
- Backlog v2: LLM/RAG + DWG (PB-10), OpenCV/YOLO (PB-13), series temporales y
  EOQ (PB-11), historial y gráficos del copilot (PB-12).
