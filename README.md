# AutoForm

Aplicación web que extrae los datos de documentos oficiales mexicanos mediante reconocimiento óptico de caracteres (OCR) y los presenta en un formulario para su revisión y captura.

El principio de diseño es que **el sistema propone y el usuario confirma**: cada dato extraído se valida automáticamente y se marca con un estado, de modo que solo requieren atención los datos que el sistema no pudo verificar.

## Contenido

- [Funcionalidades](#funcionalidades)
- [Requisitos](#requisitos)
- [Instalación y ejecución](#instalación-y-ejecución)
- [Uso](#uso)
- [Comandos](#comandos)
- [Configuración](#configuración)
- [Arquitectura](#arquitectura)
- [Pruebas y medición de precisión](#pruebas-y-medición-de-precisión)
- [Privacidad y manejo de datos](#privacidad-y-manejo-de-datos)
- [Solución de problemas](#solución-de-problemas)

## Funcionalidades

**Documentos compatibles**

| Documento | Datos que se extraen |
|---|---|
| CURP | CURP, nombre(s), primer y segundo apellido, fecha de nacimiento, sexo, entidad de nacimiento |
| INE (credencial para votar) | CURP, nombre(s), primer y segundo apellido, fecha de nacimiento, sexo, clave de elector |
| Acta de nacimiento | CURP, nombre(s), primer y segundo apellido, fecha y lugar de nacimiento, sexo, nombre del padre y de la madre |

**Formatos de entrada:** fotografías (JPG, PNG) y PDF, de hasta 10 MB. Los PDF con capa de texto (por ejemplo, la CURP descargada de gob.mx) se leen directamente, sin OCR. Las fotografías y los documentos escaneados pasan por el OCR, que recorta automáticamente el documento cuando la imagen incluye el fondo.

**Validación automática:**

- Dígito verificador de la CURP.
- Nombre y apellidos contra las letras que codifica la CURP.
- Fecha de nacimiento y sexo contra los datos contenidos en la CURP.
- Clave de elector contra el nombre y la CURP.

**Estados de cada dato**

| Estado | Significado |
|---|---|
| Correcto | Dato leído y verificado; no requiere acción. |
| Por revisar | El sistema no pudo verificarlo; debe compararse con el documento. |
| No encontrado | El dato no se localizó en el documento; puede capturarse manualmente. |

Todos los datos pueden corregirse en pantalla antes de copiarse.

## Requisitos

- Windows 10 u 11.
- Python 3.12. Para instalarlo:

  ```powershell
  winget install -e --id Python.Python.3.12 --scope user
  ```

  Después de la instalación, cerrar y volver a abrir la terminal o VS Code.
- Conexión a internet solo durante la primera ejecución, para descargar las dependencias y los modelos de OCR.

No es necesario crear ni activar manualmente un entorno virtual: el script de ejecución lo hace.

## Instalación y ejecución

1. Clonar el repositorio y abrir una terminal en su carpeta.
2. Ejecutar:

   ```powershell
   .\run.ps1
   ```

   Si la política de ejecución de PowerShell bloquea el script, usar `run.cmd` (también funciona desde `cmd` o con doble clic).
3. Abrir **http://127.0.0.1:8000** en el navegador.

La primera ejecución crea el entorno virtual, instala las dependencias y descarga los modelos de OCR; puede tardar varios minutos. Las ejecuciones posteriores inician de inmediato y no requieren internet.

`run.ps1` realiza los siguientes pasos:

1. Crea el entorno virtual `.venv` con Python 3.12, si no existe.
2. Instala `requirements-dev.txt` (que incluye `requirements.txt`) solo cuando alguno de los dos archivos cambió desde la última instalación.
3. Si la instalación falla, se detiene con un mensaje de error y la reintenta en la siguiente ejecución.
4. Descarga los modelos de PaddleOCR la primera vez; sin conexión, muestra un aviso y lo reintenta después.
5. Inicia el servidor o ejecuta las pruebas con el Python de `.venv`.

## Uso

1. Seleccionar el tipo de documento.
2. Cargar el archivo. Se recomienda el PDF original cuando esté disponible; en fotografías, el documento debe verse completo, de frente, con buena iluminación y sin reflejos.
3. Seleccionar los datos a extraer y presionar **Leer documento**.
4. Revisar los resultados:
   - **Por revisar:** comparar con el documento y, si es correcto, presionar **Está bien**.
   - **No encontrado:** escribir el dato o presionar **No aplica** si el documento no lo incluye.
   - **Deshacer** restaura el valor leído originalmente.
5. Presionar **Copiar datos** para copiar los valores revisados al portapapeles.

## Comandos

| Comando | Descripción |
|---|---|
| `.\run.ps1` | Inicia el servidor en http://127.0.0.1:8000 |
| `.\run.ps1 test` | Ejecuta todas las pruebas |
| `.\run.ps1 test tests/test_extractor.py::test_ine_limpia` | Ejecuta una sola prueba; los argumentos adicionales se pasan a pytest (por ejemplo, `-k cruce`) |
| `.\run.ps1 setup` | Prepara el entorno sin iniciar el servidor |

En VS Code, **F5** inicia el servidor con el depurador (configuración "AutoForm: servidor") y las pruebas aparecen en el panel *Testing*.

## Configuración

Las variables de entorno se definen antes de ejecutar `run.ps1`, por ejemplo: `$env:PORT = "8080"; .\run.ps1`.

| Variable | Valores | Descripción |
|---|---|---|
| `OCR_ENGINE` | `auto` (predeterminado), `paddle`, `tesseract` | Motor de OCR. `auto` usa PaddleOCR y recurre a Tesseract si no puede iniciar. |
| `OCR_DEVICE` | `cpu` (predeterminado), `gpu` | Dispositivo de cómputo. |
| `OCR_MODELOS` | `rapido` (predeterminado), `preciso` | `preciso` usa modelos más grandes, aproximadamente 5 veces más lentos. |
| `OCR_HILOS` | Número entero | Hilos de CPU para PaddleOCR (predeterminado: todos los núcleos). |
| `OCR_PASOS` | `recorte` (predeterminado), `enderezar`, `nitidez`, `orientacion` | Pasos de preprocesamiento de fotografías, separados por coma. Ver [COMO_PROBAR.md](COMO_PROBAR.md). |
| `OCR_API_KEY` | Texto | Si se define, `/extract` exige el encabezado `X-API-Key`. |
| `CORS_ORIGINS` | Orígenes separados por coma | Desactivado si no se define. |
| `HOST`, `PORT` | Dirección y puerto | Predeterminado: `127.0.0.1:8000`. |

**Tesseract (opcional):** motor de respaldo. Es un programa de Windows, no un paquete de Python; debe instalarse con el paquete de idioma español y agregarse al `PATH`.

## Arquitectura

Servicio web en Python con FastAPI, organizado en capas:

| Carpeta | Contenido |
|---|---|
| `app/controllers/` | Rutas HTTP: página principal, `GET /documentos`, `POST /extract`. |
| `app/services/` | Lectura de imágenes y PDF, motor de OCR y extractores por tipo de documento (`extractores/`). |
| `app/models/` | Modelos de datos de la respuesta. |
| `app/views/` | Interfaz web (`index.html`). |
| `tools/` | Generador de documentos sintéticos y herramienta de medición de precisión. |
| `tests/` | Pruebas automatizadas. |

Flujo de una lectura: el documento se envía a `POST /extract` → se obtiene el texto (directamente del PDF o mediante OCR) → el extractor del tipo de documento localiza y valida cada dato → la interfaz muestra los resultados con su estado.

**Tecnologías principales:** PaddleOCR 3 (OCR), Tesseract (respaldo), PyMuPDF (PDF), OpenCV (preprocesamiento de imágenes), FastAPI y Uvicorn (servidor web), Bootstrap 5 (interfaz).

## Pruebas y medición de precisión

- `.\run.ps1 test` ejecuta las pruebas automatizadas. Todas usan datos sintéticos.
- `tools/benchmark.py` mide la precisión por campo contra documentos etiquetados e identifica los **errores silenciosos** (datos incorrectos marcados como Correcto), cuyo objetivo es 0 %.
- `tools/make_samples.py` genera documentos sintéticos para las mediciones.

El procedimiento completo se describe en [COMO_PROBAR.md](COMO_PROBAR.md).

## Privacidad y manejo de datos

- AutoForm no almacena los documentos ni los datos extraídos; el archivo se descarta al terminar la lectura.
- El OCR se ejecuta en el mismo equipo, sin enviar documentos a servicios externos.
- De forma predeterminada, el servidor solo acepta conexiones desde el mismo equipo.
- La carpeta `data/` (documentos de prueba reales y sus etiquetas) está excluida del control de versiones y **no debe subirse al repositorio**.

La interfaz incluye un aviso de privacidad, accesible desde el pie de página.

## Solución de problemas

| Problema | Solución |
|---|---|
| "No se encontró Python" o se abre Microsoft Store | Instalar Python 3.12 (ver [Requisitos](#requisitos)). Si persiste, desactivar `python.exe` y `python3.exe` en *Configuración → Aplicaciones → Configuración avanzada de aplicaciones → Alias de ejecución de aplicaciones*. |
| "La ejecución de scripts está deshabilitada" | Usar `run.cmd` en lugar de `run.ps1`. |
| `[Errno 10048] error while attempting to bind on address ('127.0.0.1', 8000)` | Otro proceso usa el puerto 8000, normalmente un servidor que quedó abierto en otra terminal. Detenerlo con **Ctrl+C** en esa terminal, o iniciar AutoForm en otro puerto: `$env:PORT = "8001"; .\run.ps1`. |
| La primera lectura tarda más que las siguientes | Es normal: en la primera lectura se cargan los modelos en memoria. |
| La página indica que se abrió desde la carpeta | La interfaz debe abrirse desde el servidor (http://127.0.0.1:8000), no con doble clic en `index.html`. |

Para identificar el proceso que ocupa el puerto 8000:

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object OwningProcess
Stop-Process -Id <PID>
```
