<#
Prepara el entorno y ejecuta AutoForm OCR. No hace falta activar el venv.

  .\run.ps1                 servidor en http://127.0.0.1:8000
  .\run.ps1 test            todos los tests (argumentos extra van a pytest)
  .\run.ps1 test tests/test_extractor.py::test_ine_limpia
  .\run.ps1 setup           solo crea/actualiza .venv

Las dependencias se reinstalan solo si cambia requirements.txt o requirements-dev.txt.
Si pip falla, el script se detiene y lo vuelve a intentar en la siguiente ejecución.
#>
param([string]$Comando = "server")
$Extra = @($args)   # argumentos adicionales (p. ej. para pytest)

$Raiz = $PSScriptRoot
$Venv = Join-Path $Raiz ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
$HashFile = Join-Path $Venv ".requirements.sha256"
$Requisitos = @("requirements.txt", "requirements-dev.txt") | ForEach-Object { Join-Path $Raiz $_ }

function Fallar([string]$msg) {
    Write-Host "ERROR: $msg" -ForegroundColor Red
    exit 1
}

function Buscar-Python {
    # Devuelve el comando para Python 3.12 como arreglo (exe + argumentos), o $null.
    # Se comprueba la versión porque 'python' puede ser el acceso directo de la Microsoft Store.
    $candidatos = @()
    if (Get-Command py -ErrorAction SilentlyContinue) { $candidatos += , @("py", "-3.12") }
    if (Get-Command python -ErrorAction SilentlyContinue) { $candidatos += , @("python") }
    foreach ($c in $candidatos) {
        $exe = $c[0]; $extra = @($c | Select-Object -Skip 1)
        try { $v = & $exe @extra --version 2>&1 | Out-String } catch { continue }
        if ($LASTEXITCODE -eq 0 -and $v -match "Python 3\.12\.") { return , $c }
    }
    return $null
}

function Hash-Requisitos {
    ($Requisitos | ForEach-Object { (Get-FileHash $_ -Algorithm SHA256).Hash }) -join ""
}

function Preparar-Entorno {
    if (-not (Test-Path $VenvPython)) {
        $py = Buscar-Python
        if (-not $py) {
            Fallar ("No se encontró Python 3.12. Instálelo con:`n" +
                    "    winget install -e --id Python.Python.3.12 --scope user`n" +
                    "y vuelva a abrir la terminal.")
        }
        $exe = $py[0]; $extra = @($py | Select-Object -Skip 1)
        Write-Host "Creando entorno virtual en .venv ..." -ForegroundColor Cyan
        & $exe @extra -m venv $Venv
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) { Fallar "No se pudo crear .venv" }
    }

    $hash = Hash-Requisitos
    $previo = if (Test-Path $HashFile) { (Get-Content $HashFile -Raw).Trim() } else { "" }
    if ($hash -ne $previo) {
        Write-Host "Instalando dependencias (la primera vez tarda varios minutos) ..." -ForegroundColor Cyan
        & $VenvPython -m pip install --disable-pip-version-check -r (Join-Path $Raiz "requirements-dev.txt")
        if ($LASTEXITCODE -ne 0) {
            Remove-Item $HashFile -ErrorAction SilentlyContinue
            Fallar "La instalación de dependencias falló (ver mensajes de pip arriba). Vuelva a ejecutar el script."
        }
        Set-Content -Path $HashFile -Value $hash -Encoding ascii
    }

    # Modelos de PaddleOCR: se descargan una vez para que AutoForm funcione sin internet.
    # Si falla (sin conexión), solo avisa y se reintenta en la siguiente ejecución.
    $modelos = if ($env:OCR_MODELOS) { $env:OCR_MODELOS } else { "rapido" }
    $marcaModelos = Join-Path $Venv ".modelos-$modelos"
    if (-not (Test-Path $marcaModelos)) {
        Write-Host "Descargando los modelos de lectura (solo la primera vez) ..." -ForegroundColor Cyan
        & $VenvPython -c "from app.services.ocr_engine import precargar_modelos; precargar_modelos()"
        if ($LASTEXITCODE -eq 0) {
            Set-Content -Path $marcaModelos -Value "ok" -Encoding ascii
        } else {
            Write-Host "AVISO: no se pudieron descargar los modelos (¿sin internet?). Se reintentará la próxima vez." -ForegroundColor Yellow
        }
    }
}

if ($Comando -notin @("server", "test", "setup")) {
    Fallar "Comando desconocido '$Comando'. Use: server (por defecto), test o setup."
}

Set-Location $Raiz
Preparar-Entorno

switch ($Comando) {
    "server" {
        Write-Host "Servidor en http://127.0.0.1:8000  (Ctrl+C para detener)" -ForegroundColor Green
        & $VenvPython main.py
    }
    "test" {
        $objetivo = @("tests")
        if ($Extra.Count) { $objetivo = $Extra }
        & $VenvPython -m pytest -q @objetivo
    }
    "setup" {
        Write-Host "Entorno listo." -ForegroundColor Green
    }
}
exit $LASTEXITCODE
