# Empaqueta el MSI de Windows desde cero, con el bytecode (.pyc) ya compilado.
#
# Briefcase borra todos los __pycache__ del bundle y Nahual.exe nunca escribe
# .pyc, así que sin compileall la app recompila geophis y pandas en cada
# arranque: "Cargando..." dura 6,2 s en vez de 2,7 s (medido 2026-12-03).
#
# Uso, desde cualquier carpeta: .\empaquetar.ps1  ->  dist\Nahual-<versión>.msi

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"
$src = "build\nahual\windows\app\src"

function Invoke-Paso {
    & $py @args
    if ($LASTEXITCODE) { throw "Falló: python $args (código $LASTEXITCODE)" }
}

# Desde cero: create se niega a sobrescribir un bundle existente
if (Test-Path "build\nahual\windows") { Remove-Item "build\nahual\windows" -Recurse -Force }
Invoke-Paso -m briefcase create windows --no-input
Invoke-Paso -m briefcase build windows --no-input

# Un .pyc de otra versión de Python se ignora sin avisar: comprobar que coincida
$version = & $py -c "import sys; print(f'{sys.version_info[0]}{sys.version_info[1]}')"
if (-not (Test-Path "$src\python$version.dll")) { throw "El bundle no usa Python ${version}, los .pyc no servirían" }

# unchecked-hash: el MSI cambia las fechas de los archivos al instalar, y con
# la invalidación por fecha Python descartaría los .pyc
Invoke-Paso -m compileall -q -j 0 --invalidation-mode unchecked-hash "$src\app" "$src\app_packages"

# Sin -u: update vuelve a borrar los __pycache__
Invoke-Paso -m briefcase package windows --adhoc-sign --no-input
