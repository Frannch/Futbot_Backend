$ErrorActionPreference = "Stop"

Push-Location $PSScriptRoot
try {
    & (Join-Path $PSScriptRoot "setup.ps1")
    if ($LASTEXITCODE -ne 0) {
        throw "Falló la preparación del entorno."
    }

    

    $venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    & $venvPython -m fastapi dev app/main.py
    if ($LASTEXITCODE -ne 0) {
        throw "FastAPI terminó con un error."
    }
} finally {
    Pop-Location
}
