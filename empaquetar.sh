#!/usr/bin/env bash
# Empaqueta Nahual como paquete del sistema de Linux (.deb, .rpm o .pkg.tar.zst
# según la distro) desde cero, con el bytecode (.pyc) ya compilado.
#
# Mismo motivo que empaquetar.ps1: Briefcase borra los __pycache__ y la app,
# instalada en /usr/lib, no puede escribirlos, así que sin compileall
# recompilaría geophis y pandas en cada arranque.
#
# Se construye en la misma distro y versión que el destino: el paquete usa el
# python3 del sistema y un .pyc solo sirve para esa versión de Python.
#
# Uso: ./empaquetar.sh  ->  dist/nahual_<versión>-1~<distro>-<versión de la distro>_<arq>.deb (o .rpm)

set -euo pipefail
cd "$(dirname "$0")"
py=.venv/bin/python

if [ ! -x "$py" ]; then
    echo "Falta .venv. Créalo con el python3 del sistema:"
    echo "  python3 -m venv .venv && .venv/bin/pip install -e .[dev]"
    exit 1
fi

# Un .pyc de otra versión se ignora sin avisar: el .venv debe usar el python3 del sistema
version='import sys; print(sys.version_info[:2])'
if [ "$("$py" -c "$version")" != "$(python3 -c "$version")" ]; then
    echo "El .venv no usa la misma versión que el python3 del sistema: los .pyc no servirían"
    exit 1
fi

# Desde cero: create se niega a sobrescribir un bundle existente. Solo se
# borran las carpetas de Linux (una por distro); la de windows se queda.
if [ -d build/nahual ]; then
    find build/nahual -mindepth 1 -maxdepth 1 ! -name windows -exec rm -rf {} +
fi
"$py" -m briefcase create linux system --no-input
"$py" -m briefcase build linux system --no-input

# El código va en <bundle>/usr/lib/nahual/{app,app_packages}
paquetes=$(find build/nahual -type d -name app_packages -path '*/usr/lib/*' | head -n 1)
if [ -z "$paquetes" ]; then
    echo "No se encontró app_packages en build/nahual"
    exit 1
fi
# unchecked-hash: el gestor de paquetes cambia las fechas de los archivos al
# instalar, y con la invalidación por fecha Python descartaría los .pyc
"$py" -m compileall -q -j 0 --invalidation-mode unchecked-hash \
    "$(dirname "$paquetes")/app" "$paquetes"

# Sin -u: update vuelve a borrar los __pycache__
"$py" -m briefcase package linux system --no-input
