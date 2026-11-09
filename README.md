# AutoForm OCR

```powershell
.\run.ps1
```

Luego abra **http://127.0.0.1:8000** en el navegador.

Si PowerShell bloquea el script por la política de ejecución, use `run.cmd` (también funciona desde `cmd` o con doble clic).

La primera vez el script crea el entorno, instala las dependencias y descarga los modelos de lectura (varios minutos, requiere internet). Las siguientes veces arranca directo y funciona sin internet.

En la página eliges qué documento es (por ahora **CURP** o **INE**; Acta de Nacimiento y Comprobante de Domicilio vienen después), lo subes y revisas los datos. AutoForm lee **fotos (JPG/PNG) y PDF**. Un PDF original con texto (por ejemplo, la CURP descargada de gob.mx) se lee directo, sin OCR; las fotos y los escaneos pasan por el OCR, que recorta automáticamente el documento cuando la foto muestra la mesa o el fondo.

## Requisito único: Python 3.12

Solo se instala una vez por equipo:

```powershell
winget install -e --id Python.Python.3.12 --scope user
```

Después cierre y vuelva a abrir VS Code / la terminal. No hace falta crear ni activar el entorno virtual a mano: el script lo hace.

## Otros comandos

| Comando | Qué hace |
|---|---|
| `.\run.ps1` | Arranca el servidor en http://127.0.0.1:8000 |
| `.\run.ps1 test` | Ejecuta todos los tests |
| `.\run.ps1 test tests/test_extractor.py::test_ine_limpia` | Ejecuta un solo test (cualquier argumento extra se pasa a pytest, p. ej. `-k cruce`) |
| `.\run.ps1 setup` | Solo prepara el entorno, sin arrancar nada |

En VS Code: **F5** arranca el servidor con el depurador (configuración "AutoForm: servidor"), y los tests aparecen en el panel de Testing.

## Qué hace `run.ps1`

1. Si no existe `.venv`, busca Python 3.12 y lo crea.
2. Instala `requirements-dev.txt` (que incluye `requirements.txt`) **solo si alguno de los dos cambió** desde la última instalación.
3. Si pip falla, se detiene con un error y lo reintenta en la siguiente ejecución, en vez de dejar el entorno incompleto sin avisar.
4. Descarga los modelos de PaddleOCR la primera vez (si no hay internet, solo avisa y lo reintenta después).
5. Ejecuta el servidor o los tests con el Python de `.venv`.

## Opcional

- **Tesseract** (motor OCR de respaldo si PaddleOCR no puede iniciar): es un programa de Windows, no un paquete de Python. Instálelo con el idioma español y agréguelo al PATH.
- **Variables de entorno** (defínalas antes de `.\run.ps1`, p. ej. `$env:PORT = "8080"`):

| Variable | Valores |
|---|---|
| `OCR_ENGINE` | `auto` (defecto), `paddle`, `tesseract` |
| `OCR_DEVICE` | `cpu` (defecto), `gpu` |
| `OCR_MODELOS` | `rapido` (defecto, unos segundos por foto), `preciso` (modelos más grandes, ~5x más lento) |
| `OCR_PASOS` | Pasos de preprocesado de fotos (defecto `recorte`; también `enderezar`, `nitidez`; ver [COMO_PROBAR.md](COMO_PROBAR.md)) |
| `OCR_API_KEY` | Si se define, `/extract` exige el encabezado `X-API-Key` |
| `CORS_ORIGINS` | Orígenes permitidos, separados por coma |
| `HOST`, `PORT` | Dirección del servidor (defecto `127.0.0.1:8000`) |

## Problemas comunes

- **"No se encontró Python" / se abre la Microsoft Store:** Python no está instalado o Windows usa su acceso directo. Instale Python (arriba) y, si persiste, desactive `python.exe` y `python3.exe` en Configuración → Aplicaciones → Configuración avanzada de aplicaciones → Alias de ejecución de aplicaciones.
- **"la ejecución de scripts está deshabilitada":** use `run.cmd` en lugar de `run.ps1`.
- **`[Errno 10048] error while attempting to bind on address ('127.0.0.1', 8000)`:** ya hay otro servidor usando el puerto 8000 (normalmente uno que quedó abierto en otra terminal). Opciones:
  - Busque esa terminal y deténgalo con **Ctrl+C**.
  - O vea qué proceso lo ocupa y termínelo:
    ```powershell
    Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object OwningProcess
    Stop-Process -Id <PID>
    ```
  - O arranque en otro puerto: `$env:PORT = "8001"; .\run.ps1` y abra http://127.0.0.1:8001.
- **La primera lectura después de arrancar tarda más:** se cargan los modelos en memoria (unos segundos). Si nunca se descargaron, también los descarga (requiere internet).
- **No abra `app/views/index.html` con doble clic:** la página debe abrirse desde el servidor.

Para medir la eficacia del OCR, vea [COMO_PROBAR.md](COMO_PROBAR.md).
