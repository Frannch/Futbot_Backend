$ErrorActionPreference = "Stop"

Push-Location $PSScriptRoot
try {
    $venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

    if (-not (Test-Path $venvPython)) {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            & py -3 -m venv .venv
        } else {
            & python -m venv .venv
        }

        if ($LASTEXITCODE -ne 0) {
            throw "No se pudo crear el entorno virtual. Instala Python 3.12 o superior."
        }
    }

    & $venvPython -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw ".venv debe usar Python 3.12 o superior. Renombra .venv y vuelve a ejecutar este script."
    }

    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo actualizar pip dentro de .venv."
    }

    & $venvPython -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudieron instalar las dependencias de requirements.txt."
    }

    $envFile = Join-Path $PSScriptRoot ".env"
    if (-not (Test-Path $envFile)) {
        Copy-Item (Join-Path $PSScriptRoot ".env.example") $envFile
    }

    Write-Host "Entorno listo. Para iniciar el backend ejecuta .\start.ps1"
} finally {
    Pop-Location
}
