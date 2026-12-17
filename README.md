# Nahual

**Convierte archivos SIG entre formatos en segundos: shp, gpkg, geojson, kml,
kmz, gpx, csv y Excel. Una herramienta ligera y simple, para estudiantes y
profesionales.**

![Windows](https://img.shields.io/badge/Windows-supported-0078D6?logo=windows&logoColor=white)
![Linux](https://img.shields.io/badge/Linux-supported-FCC624?logo=linux&logoColor=white)
![geophis](https://img.shields.io/badge/motor-geophis-2E7D32)
![Idioma: español](https://img.shields.io/badge/idioma-espa%C3%B1ol-orange)
[![Licencia: GPL v3](https://img.shields.io/badge/licencia-GPL--3.0--or--later-blue)](LICENSE)

Nahual es una app de escritorio que convierte un archivo SIG a otro formato:
eliges el archivo, el formato de salida y la carpeta, y pulsas **Convertir**.
De paso puede cambiar la geometría: unir puntos de campo en una línea o un
polígono, sacar los vértices o el centro de cada entidad. Funciona en Windows y
Linux, sin cuenta y sin conexión. La conversión la hace
[geophis](https://github.com/antruc/geophis).

```
levantamiento.xlsx ──► Nahual ──► levantamiento.kmz (un polígono por predio, listo para Google Earth)
```

Úsala cuando:

- Tienes **puntos de GPS en un Excel** y los necesitas como capa, línea o polígono
- Alguien te pide el dato **en otro formato**: KMZ para Google Earth, SHP o GPKG para un SIG, GPX para un GPS
- Necesitas **la tabla de una capa** en Excel o CSV, con las coordenadas si es de puntos
- Quieres una conversión **rápida sin abrir un proyecto** en un programa SIG

![Nahual en Linux](docs/nahual-linux.png)
![Nahual en Windows](docs/nahual-windows.png)

## Contenido

- [Para qué sirve](#para-qué-sirve)
- [Uso](#uso)
- [Instalación](#instalación)
- [Compilar](#compilar)
- [Desarrollo](#desarrollo)
- [Limitaciones conocidas](#limitaciones-conocidas)
- [Licencia](#licencia)
- [Créditos](#créditos)

## Para qué sirve

**Qué cubre:**

| Formato | Entrada | Salida |
|---|---|---|
| Shapefile (`.shp`) | sí | sí |
| GeoPackage (`.gpkg`) | sí, la capa que elijas o todas | sí |
| GeoJSON (`.geojson`) | sí | sí |
| KML, KMZ | sí, todas las capas o la que elijas | sí |
| GPX | sí, waypoints, rutas y tracks juntos o por separado | sí, puntos y líneas |
| CSV, Excel (`.xlsx`) | sí, con columnas X/Y. Un CSV también con columna `WKT` | sí, la tabla. Las capas de puntos llevan X/Y o LAT/LON, y Z si tienen elevación |

| Cambio de geometría | Entrada | Opciones |
|---|---|---|
| Puntos a línea | puntos | Agrupar por (una línea por grupo), Ordenar por |
| Puntos a polígono | puntos | Agrupar por, Forma: por orden, convexa o cóncava. Con Forma por orden, también Ordenar por |
| Línea a polígono, polígono a línea | líneas, polígonos | ninguna |
| Entidad a punto | líneas, polígonos | ninguna |
| Vértices a puntos | líneas, polígonos | ninguna |

**Archivos con puntos, líneas y polígonos juntos**, como los que exporta Gaia GPS
o Google Earth: la opción **Todo (un archivo por tipo)** del menú **Capa** guarda
`gaia_puntos.shp`, `gaia_lineas.shp` y `gaia_poligonos.shp`, y al terminar dice
cuántos elementos lleva cada uno. A GPX escribe un solo archivo.

**Lo que te ahorra:**

- **Buscar códigos EPSG.** Si las coordenadas están en grados, se usa WGS84 sin preguntar. Si están en metros y el archivo no dice su sistema, eliges la zona UTM, el hemisferio y el datum de un menú. NAD27 solo se ofrece donde existe: hemisferio norte, zonas 1 a 22
- **Configurar columnas.** En un CSV o Excel, las columnas X/Y se reconocen por su nombre (`x`, `este`, `longitud`, `POINT_X`...) y vienen ya elegidas; si no, la ventana las pide
- **Dibujar polígonos a mano.** Los puntos de un levantamiento se unen en un polígono o una línea, uno por cada valor de un campo (predio, parcela, recorrido). Si las filas no vienen en orden de recorrido, **Ordenar por** las ordena antes de unirlas
- **Conversiones que no funcionan.** El menú de geometría solo ofrece lo que encaja con tu archivo y con el formato de salida: un GPX no admite polígonos, una tabla no guarda líneas
- **Perder datos sin enterarte.** Si una fila no tenía coordenadas o una geometría no cabe en el formato, la ventana lo dice al terminar. Si no se perdió nada, solo dice **Listo**
- **Pisar archivos.** La salida toma el nombre de la entrada (`predio.shp` da `predio.kmz`). Si ya existe, se guarda como `predio (1).kmz` y la ventana lo avisa antes de convertir
- **Descifrar errores técnicos.** Los errores salen en español y dicen qué falló. El detalle en inglés de GDAL va al log, no a la ventana

## Uso

1. Pulsa **Entrada** y elige el archivo, o arrástralo a la ventana
2. Elige el formato en **Salida como**. Aparecen solo los campos que tu archivo necesita: capa, columnas X/Y, zona UTM o geometría
3. Si cambias la **Geometría**, revisa **Agrupar por**, **Forma** y **Ordenar por** cuando aparezcan
4. Revisa la **Carpeta**: por defecto es la del archivo de entrada
5. Pulsa **Convertir**. Cuando diga **Listo**, pulsa **Abrir carpeta**

Un CSV o Excel lleva un punto por fila y los nombres de las columnas en la
primera:

| predio | orden | x | y |
|---|---|---|---|
| El Roble | 1 | 500000.5 | 2270000.2 |
| El Roble | 2 | 500100.0 | 2270000.0 |
| El Roble | 3 | 500100.0 | 2270080.7 |

Con coordenadas en grados, las columnas pueden ser `lon` y `lat` (`-104.9990`,
`20.5288`). Las demás columnas son opcionales y pasan como campos: aquí `predio`
sirve para **Agrupar por** y `orden` para **Ordenar por**.

El formato, el cambio de geometría, la forma del polígono, la zona UTM, el
hemisferio y el datum se recuerdan para la siguiente vez, junto con las últimas
carpetas de entrada y salida. Se guardan en `Nahual.ini`, dentro de
`%APPDATA%\dev.antruc` en Windows o `~/.config/dev.antruc` en Linux: bórralo
para volver a los valores de inicio.

El detalle técnico de los errores y los avisos que no salen en la ventana van
al log. En Windows hay un archivo por cada vez que abres la app, en
`%LOCALAPPDATA%\Antruc\Nahual\Logs`. En Linux no hay archivo: abre la app con
`nahual` desde una terminal y el log sale ahí.

## Instalación

Los instaladores para Windows (`.msi`) y Linux (`.deb`) están en las
[versiones de GitHub](https://github.com/antruc/nahual/releases). El de Windows
incluye Python y todas las dependencias: no hay nada más que instalar. El de
Linux usa el Python del sistema, así que solo sirve en la distro y versión para
la que se construyó.

En Windows, el primer arranque tras instalar puede tardar unos 10 a 20 s: Microsoft
Defender analiza cada archivo nuevo. Los siguientes, unos 4 s. El MSI no está
firmado, así que SmartScreen avisa al instalarlo.

## Compilar

### Requisitos

| Qué | Versión |
|---|---|
| [Python](https://www.python.org/downloads/) | 3.13 |
| [Briefcase](https://briefcase.readthedocs.io/) | 0.4.7 |
| Sistema | Windows o Linux |

### Pasos

1. Clona el repositorio:

   ```bash
   git clone https://github.com/antruc/nahual.git
   ```

2. Entra y crea un entorno virtual con Python 3.13 (en Windows: `py -3.13 -m venv .venv`):

   ```bash
   cd nahual && python3.13 -m venv .venv
   ```

3. Actívalo (en Windows: `.venv\Scripts\activate`):

   ```bash
   source .venv/bin/activate
   ```

4. Instala Nahual en modo editable con Briefcase, pytest y Ruff:

   ```bash
   pip install -e .[dev]
   ```

5. Abre la app desde el código:

   ```bash
   briefcase dev
   ```

6. Genera el instalador. En Windows (deja `dist\Nahual-<versión>.msi`):

   ```powershell
   .\empaquetar.ps1
   ```

   En Linux (deja en `dist/` un `.deb`, `.rpm` o `.pkg.tar.zst` según la distro):

   ```bash
   ./empaquetar.sh
   ```

Usa los scripts en lugar de `briefcase package`: construyen desde cero y
compilan el bytecode (`.pyc`) antes de empaquetar, con lo que la app arranca en
la mitad de tiempo. En Linux, construye en la misma distro y versión donde se va
a instalar: el paquete usa el Python del sistema, y el `.venv` tiene que ser de
esa misma versión aunque no sea la 3.13. macOS no está soportado. Para
otros formatos de paquete, ve el
[tutorial de BeeWare](https://tutorial.beeware.org/en/latest/tutorial/tutorial-0/).

## Desarrollo

Con el entorno virtual activado:

```bash
briefcase dev          # abre la app desde el código
briefcase dev --test   # corre las pruebas
briefcase dev -r       # reinstala las dependencias tras cambiar pyproject.toml
ruff check .           # revisa el estilo y los errores comunes
```

En Windows, si `briefcase` sale sin decir nada, usa `python -m briefcase`

| Ruta | Qué hace |
|---|---|
| [src/nahual/app.py](src/nahual/app.py) | Ventana, `convertir()`, `convertir_todo()`, tablas de formatos y geometrías, y textos de la interfaz |
| [tests/test_convertir.py](tests/test_convertir.py) | Cada cambio de geometría con archivos reales, validaciones, zona UTM y avisos |
| [tests/test_todo.py](tests/test_todo.py) | Conversión de todas las capas, un archivo por tipo de geometría |
| [tests/test_ventana.py](tests/test_ventana.py) | La ventana sin pantalla: menús que aparecen según la entrada, franja de estado y aviso al cerrar |
| [empaquetar.ps1](empaquetar.ps1), [empaquetar.sh](empaquetar.sh) | Instalador de Windows y paquete de Linux |
| [pyproject.toml](pyproject.toml) | Versiones fijas y la lista de lo que se quita del paquete |

`convertir(origen, carpeta, tipo, geometria, ...)` no depende de la ventana: se
puede llamar y probar sola. Las versiones de geophis y PySide6 están fijas en
[pyproject.toml](pyproject.toml): al subirlas, corre las pruebas antes de
empaquetar.

## Limitaciones conocidas

- Un archivo de entrada por conversión, sin lotes
- A CSV y Excel se convierte una sola capa: si el archivo trae más, la ventana lo avisa
- De un Excel se lee solo la primera hoja, y en CSV y Excel la primera fila tiene que ser el encabezado
- No lee coordenadas con separador de miles ni en grados, minutos y segundos
- A GPX solo pasan los campos que el formato admite (nombre, descripción, elevación...), salvo de GPX a GPX, que copia todo. En un shp los nombres de campo se cortan a 10 caracteres y los textos a 254. La ventana avisa de los campos y los textos; los nombres cortados van solo al log
- **Todo** no cambia la geometría: para eso, elige una capa
- **Todo** usa una sola zona UTM para las capas de un GeoPackage que no dicen su sistema. Si unas están en grados y otras en metros, da error: convierte cada una por separado
- Al unir puntos, la elevación se conserva solo si la traen todos. En un KML, un punto sin elevación queda con 0 y sin aviso
- Un área guardada en un GPX sale como línea, porque GPX no tiene polígonos. Para conservarla, exporta en KML o GeoJSON
- Si **Todo** falla a la mitad, los archivos ya escritos se quedan en la carpeta
- Sin Cancelar: una conversión no se puede cortar a la mitad. Cerrar la ventana durante una conversión pide confirmación
- La forma cóncava siempre usa el ajuste más ceñido: no hay control para aflojarla
- Un archivo sin sistema de coordenadas se toma como WGS84 si todos sus valores caben en el rango de grados. Una malla local con coordenadas pequeñas se confundiría con grados
- Si tus datos están en NAD27 y dejas WGS84 en el menú de datum, caen unos 200 m desplazados: la app no lo puede notar
- Con NAD27, el cambio a WGS84 tiene unos 12 m de exactitud: es la única transformación del registro EPSG que cubre México
- No lee `.xls`, dxf, gml ni gdb
- Windows y Linux solamente: macOS no está soportado

## Licencia

Copyright (C) 2026 Antruc

Nahual es software libre: puedes redistribuirlo y modificarlo bajo los
términos de la [Licencia Pública General de GNU](LICENSE) publicada por la
Free Software Foundation, versión 3 o (a tu elección) cualquier posterior
(`GPL-3.0-or-later`). Se entrega sin garantía.

Los instaladores incluyen Qt y PySide6 sin cambios, bajo su propia licencia
LGPL-3.0.

## Créditos

- [geophis](https://github.com/antruc/geophis): lectura, conversión y escritura de los archivos
- [geopandas](https://geopandas.org), [pyogrio](https://pyogrio.readthedocs.io) y [pyproj](https://pyproj4.github.io/pyproj/): vector, formatos y proyecciones, a través de geophis
- [PySide6](https://doc.qt.io/qtforpython-6/) de The Qt Company: la interfaz
- [Briefcase](https://github.com/beeware/briefcase) de BeeWare: los instaladores
