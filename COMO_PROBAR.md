# Medir la eficacia

Para instalar y arrancar el proyecto, vea [README.md](README.md). Ejecute primero `.\run.ps1 setup` para tener el entorno listo; los comandos de abajo usan el Python de `.venv`.

**Accuracy** = campos correctos ÷ campos esperados (cuenta como correcto aunque el sistema lo marque "Revísalo"). **Meta: 80% en cada tipo de documento.**
**Error silencioso** = campo mal leído que el sistema marcó como correcto (nadie lo revisaría). Debe tender a 0%.

## Con documentos reales (lo que cuenta para la meta)

Copie los documentos en su carpeta según el tipo. Se aceptan fotos (JPG/PNG) y PDF:

    data/real/curp/   data/real/ine/   data/real/acta/   data/real/comprobante/

En cada carpeta cree un `labels.json` con los datos correctos de cada archivo (solo los campos que trae ese documento):

    {
      "ine_01.jpg": {"curp": "...", "nombre": "...", "apellido_paterno": "...", "apellido_materno": "...",
                     "fecha_nacimiento": "DD/MM/AAAA", "clave_elector": "...", "sexo": "H"},
      "curp_01.pdf": {"curp": "...", "nombre": "...", "apellido_paterno": "...", "apellido_materno": "..."}
    }

Nombres de campo por tipo (los de Acta y Comprobante son provisionales hasta la Fase 2):

| Tipo | Campos |
|---|---|
| CURP | `curp`, `nombre`, `apellido_paterno`, `apellido_materno`, `fecha_nacimiento`, `sexo`, `entidad_nacimiento` |
| INE | `curp`, `nombre`, `apellido_paterno`, `apellido_materno`, `fecha_nacimiento`, `sexo`, `clave_elector` |

El nombre de la carpeta decide qué extractor se usa (`data/real/curp` → CURP). Formatos: fechas `DD/MM/AAAA`, sexo `H`/`M`, entidad en mayúsculas sin acentos (p. ej. `CIUDAD DE MEXICO`).
| Acta | `nombre`, `apellido_paterno`, `apellido_materno`, `fecha_nacimiento`, `curp`, `lugar_nacimiento` |
| Comprobante | `titular`, `calle`, `colonia`, `cp`, `municipio`, `fecha_emision` |

Ejecute todos los tipos a la vez (al final muestra un resumen):

    .venv\Scripts\python.exe tools/benchmark.py data/real

Cada carpeta queda con un `errores.csv` (se abre en Excel) con los campos mal leídos o no encontrados.
Todo lo que está dentro de `data/` **no se sube a git** (son datos personales).

## Con datos sintéticos (personas ficticias)

Sirve para probar cambios rápido. 4 niveles: `limpio`, `medio`, `dificil` y `foto` (simula una foto de celular en perspectiva):

    .venv\Scripts\python.exe tools/make_samples.py -n 10 --out data/samples
    .venv\Scripts\python.exe tools/benchmark.py data/samples/medio

## Comparar configuraciones

Defina la variable antes del benchmark (en la misma terminal):

| Variable | Para qué |
|---|---|
| `$env:OCR_MODELOS = "preciso"` | Modelos más grandes (~5x más lentos) contra `rapido` (por defecto) |
| `$env:OCR_PASOS = "recorte,enderezar"` | Activar solo algunos pasos de preprocesado (por defecto `recorte`; también `enderezar` y `nitidez`; `orientacion` agrega fotos giradas 90/180°) |
| `$env:OCR_ENGINE = "tesseract"` | Comparar contra Tesseract (requiere instalarlo) |

Para volver a lo normal: `Remove-Item Env:OCR_MODELOS` (o cierre la terminal).
