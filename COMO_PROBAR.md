# Medir la eficacia

Para instalar y arrancar el proyecto, vea [README.md](README.md). Ejecute primero `.\run.ps1 setup` para tener el entorno listo; los comandos de abajo usan el Python de `.venv`.

Con datos sintéticos (personas ficticias, 3 niveles de deterioro):

    .venv\Scripts\python.exe tools/make_samples.py -n 10 --out data/samples
    .venv\Scripts\python.exe tools/benchmark.py data/samples/limpio
    .venv\Scripts\python.exe tools/benchmark.py data/samples/medio
    .venv\Scripts\python.exe tools/benchmark.py data/samples/dificil

Nota: `make_samples.py` usa una fuente con ruta de Linux y hoy falla en Windows (problema conocido).

Con documentos REALES: ponga las fotos en una carpeta con un labels.json con los datos correctos:

    {"foto1.jpg": {"curp": "...", "nombre": "...", "apellido_paterno": "...", "apellido_materno": "...",
                   "fecha_nacimiento": "DD/MM/AAAA", "clave_elector": "...", "sexo": "H"}}
    .venv\Scripts\python.exe tools/benchmark.py mi_carpeta

Las carpetas dentro de `data/` no se suben a git (pueden contener datos personales).

Para comparar motores: `$env:OCR_ENGINE = "paddle"` o `$env:OCR_ENGINE = "tesseract"` antes del benchmark.
Métrica clave: "error silencioso" (campo mal leído marcado como OK). Debe ser 0%.
