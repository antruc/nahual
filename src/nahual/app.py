"""Nahual.

Convierte un archivo SIG a otro formato con geophis. Se elige un archivo de
entrada y una carpeta de salida; la conversión corre en un hilo aparte.
"""

import contextlib
import functools
import io
import os
import pathlib
import re
import sys
import threading
import traceback
import warnings

from PySide6.QtCore import QObject, QSettings, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# La asigna cargar_geophis(). Importar geophis tarda segundos, así que la
# ventana sale antes. geophis es el único import SIG: sus errores ya vienen en
# español.
geo = None


def cargar_geophis():
    """Importa geophis en la variable global del módulo.

    Lento la primera vez (segundos): la app la llama desde el hilo de trabajo
    al arrancar. Las llamadas siguientes solo reasignan el módulo en caché.
    Apaga los reportes de geophis (`cargar: '...' N entidades`): son para
    scripts. Los avisos salen igual y los separa avisos_para_usuario().
    """
    global geo
    import geophis as geo
    geo.MOSTRAR = False


# Textos de la interfaz. Solo español: geophis también responde en español.
T = {
    "pista_entrada": "Selecciona o arrastra el archivo de entrada",
    "pista_carpeta": "Selecciona carpeta de destino",
    "entrada": "Entrada",
    "carpeta": "Carpeta",
    "convertir": "Convertir",
    "salida_como": "Salida como",
    "geometria": "Geometría",
    "capa": "Capa",
    "todo": "Todo (un archivo por tipo)",
    "todo_gpx": "Todo (un solo archivo)",
    "x": "X",
    "y": "Y",
    "zona": "Zona UTM",
    "campo": "Agrupar por",
    "forma": "Forma",
    "sin_grupo": "(ninguno)",
    "orden": "Ordenar por",
    "sin_orden": "(como vienen)",
    "dialogo_entrada": "Archivo de entrada",
    "dialogo_carpeta": "Carpeta de destino",
    "uno_solo": "Error: Arrastra un solo archivo",
    "faltan_datos": "Error: Elige entrada, formato de salida y carpeta",
    "faltan_xy": "Error: Elige las columnas X e Y",
    "elige_tipo": "Elige el formato de salida",
    "carpeta_mala": "Error: La carpeta de salida no existe o no se puede escribir",
    "aviso": "Aviso: {}",
    "cargando": "Cargando...",
    "leyendo": "Leyendo...",
    "abrir": "Abrir carpeta",
    "convirtiendo": "Convirtiendo...",
    "listo": "Listo: {}",
    "destino_ocupado": "Se guardará como {}: {} ya existe en esta carpeta",
    "destino_ocupado_todo": "Ya hay archivos con el nombre {} en esta carpeta:"
                            " los nuevos se llamarán {}",
    "capas_fuera": "solo se convierte la capa {}, el archivo trae {} más."
                   " Para llevarlas todas, elige un formato que no sea tabla",
    "fallo": "Error inesperado",
    "salir_en_curso": "Hay una conversión en curso. Si sales ahora, el archivo de"
                      " salida puede quedar incompleto.\n\n¿Salir de todos modos?",
}

# Textos de la forma del polígono -> puntos_a_poligono(forma=)
# ponytail: la cóncava usa lado_max=0 (la más ajustada), sin control en la ventana
FORMAS = {"Por orden": "orden", "Convexa": "convexa", "Cóncava": "concava"}


def elegir_archivo(rutas):
    """Devuelve el archivo soltado como pathlib.Path, o None.

    Solo se acepta un archivo: una carpeta, varios elementos o ninguno dan
    None.
    """
    if len(rutas) != 1:
        return None
    ruta = pathlib.Path(rutas[0])
    return ruta if ruta.is_file() else None


# Un shp es varios archivos con el mismo nombre: cualquiera de ellos ocupa el nombre,
# porque geophis reemplaza el juego entero (_JUEGO en geophis/_rutas.py)
HERMANOS_SHP = ("shp", "shx", "dbf", "prj", "cpg", "qix", "sbn", "sbx", "fbn", "fbx", "fix",
                "ain", "aih", "idm", "ind", "ixs", "mxs", "qmd", "shp.xml")


# Lo que geo.convertir_todo() añade al nombre; "" cuando escribe un solo archivo
SUFIJOS_TODO = ("", "_puntos", "_lineas", "_poligonos")


def ruta_destino(origen, carpeta, tipo, todo=False):
    """Devuelve carpeta/<nombre de origen>.<tipo>, con sufijo numerado si ya existe.

    Nunca sobrescribe: en shp el nombre está ocupado si existe cualquiera de
    sus archivos hermanos, porque geophis los pisaría. Con todo, también si lo
    está el de cualquiera de los tipos que puede escribir convertir_todo().
    No distingue mayúsculas: geophis reemplaza `predio.KML` al escribir
    `predio.kml`, también en Linux, donde son dos archivos.
    """
    base = pathlib.Path(origen).stem
    exts = HERMANOS_SHP if tipo == "shp" else (tipo,)
    destino, n = pathlib.Path(carpeta) / f"{base}.{tipo}", 1
    sufijos = SUFIJOS_TODO if todo else ("",)
    try:
        nombres = {nombre.lower() for nombre in os.listdir(carpeta)}
    except OSError:  # no existe todavía o no se puede leer: geophis da el error
        nombres = set()

    def ocupado(nombre):
        if any(f"{nombre}.{e}" in nombres for e in exts):
            return True
        # Índices de ArcGIS, uno por campo: capa.CAMPO.atx
        return tipo == "shp" and any(
            otro.startswith(f"{nombre}.") and otro.endswith(".atx") for otro in nombres)

    while any(ocupado(f"{destino.stem}{s}".lower()) for s in sufijos):
        destino = destino.with_name(f"{base} ({n}).{tipo}")
        n += 1
    return destino


def aviso_destino(origen, carpeta, tipo, todo=False):
    """Texto que dice el nombre real de la salida si el natural está ocupado, si no None."""
    destino = ruta_destino(origen, carpeta, tipo, todo)
    base = pathlib.Path(origen).stem
    natural = f"{base}.{tipo}"
    if destino.name == natural:
        return None
    if todo:  # sin extensión: cada archivo puede llevar el sufijo de su tipo
        return T["destino_ocupado_todo"].format(base, destino.stem)
    return T["destino_ocupado"].format(destino.name, natural)


# Extensiones de entrada por lector. Las de GDAL aceptan capa= (multicapa) y crs=.
ENT_TABLA = {"csv", "xlsx"}  # cargar_puntos(x, y, epsg); .xls necesita xlrd
ENT_GDAL = {"shp", "geojson", "gpkg", "kml", "kmz"}  # cargar(capa, crs)
ENT_EXT = ENT_TABLA | ENT_GDAL | {"gpx"}

# Tipos de salida: guardar() para capas, exportar_tabla() para solo la tabla.
SAL_CAPA = ["shp", "gpkg", "geojson", "kml", "kmz", "gpx"]
SAL_TABLA = ["csv", "xlsx"]
SAL_EXT = SAL_CAPA + SAL_TABLA


# Cambio de geometría: clave -> (familias de entrada que acepta, familia que
# escribe, función). Familias como las da leer_cabecera(). Entrada None =
# cualquiera; salida None = la de la entrada. Las familias solo arman el menú:
# geophis mismo rechaza una entrada que no encaja.
GEOM = {
    "sin_cambio": (None, None, lambda g, **_: g),
    "puntos_a_linea": ({"Point"}, "LineString",
                       lambda g, campo=None, **_: geo.puntos_a_linea(g, campo)),
    "puntos_a_poligono": (
        {"Point"}, "Polygon",
        lambda g, campo=None, forma="orden", **_: geo.puntos_a_poligono(g, campo, forma),
    ),
    "linea_a_poligono": ({"LineString"}, "Polygon", lambda g, **_: geo.linea_a_poligono(g)),
    "poligono_a_linea": ({"Polygon"}, "LineString", lambda g, **_: geo.poligono_a_linea(g)),
    "entidad_a_punto": ({"LineString", "Polygon"}, "Point",
                        lambda g, **_: geo.entidad_a_punto(g)),
    "vertices_a_puntos": ({"LineString", "Polygon"}, "Point",
                          lambda g, **_: geo.vertices_a_puntos(g)),
}


def extension(ruta):
    """Extensión de ruta en minúsculas y sin punto; error si no se soporta."""
    ext = pathlib.Path(ruta).suffix.lower().lstrip(".")
    if ext not in ENT_EXT:
        raise ValueError(f"Formato de entrada no soportado: .{ext}")
    return ext


def convertir(origen, carpeta, tipo, geometria="sin_cambio", capa=None, x=None,
              y=None, epsg=None, campo=None, forma="orden", orden=None):
    """Convierte origen en carpeta como <nombre>.<tipo>. Devuelve la ruta escrita.

    orden: columna por la que se ordenan las filas antes del cambio de
    geometría; unir puntos sigue el orden de las filas. Función pura, sin
    interfaz: los errores de geophis (en español) suben tal cual.
    """
    if tipo not in SAL_EXT:
        raise ValueError(f"Tipo de salida no soportado: {tipo}")
    cargar_geophis()
    extension(origen)  # formato de entrada no soportado: error de nahual
    fn = GEOM[geometria][2]
    destino = ruta_destino(origen, carpeta, tipo)

    def transformar(g):
        return fn(geo.ordenar_filas(g, orden) if orden else g, campo=campo, forma=forma)

    # None si no hay nada que cambiar: solo así geophis copia de GPX a GPX con
    # la hora de cada punto
    sin_cambio = geometria == "sin_cambio" and not orden
    geo.convertir(origen, destino, capa, x=x, y=y, crs=epsg,
                  transformar=None if sin_cambio else transformar)
    return destino


def convertir_todo(origen, carpeta, tipo, epsg=None):
    """Convierte todas las capas de origen, un archivo por tipo de geometría.

    Devuelve la lista de rutas escritas: una sola si hay un solo tipo o la
    salida es gpx, que admite puntos y líneas juntos.
    """
    if tipo not in SAL_CAPA:
        raise ValueError(f"Tipo de salida no soportado: {tipo}")
    cargar_geophis()
    extension(origen)
    destino = ruta_destino(origen, carpeta, tipo, todo=True)
    return [pathlib.Path(r) for r in geo.convertir_todo(origen, destino, crs=epsg)]


def ofrece_todo(info, tipo):
    """True si hay más de una capa, o varios tipos que no caben en un shp.

    Una GeometryCollection tampoco cabe: convertir_todo() la parte por tipo.
    """
    if "xy" in info or tipo not in SAL_CAPA:
        return False
    tipos = info["tipos"] or set()
    return len(info["capas"]) > 1 or (
        tipo == "shp" and (len(tipos) > 1 or "GeometryCollection" in tipos))


def todo_por_defecto(origen, info):
    """True si conviene convertir todo sin que el usuario lo pida.

    Las capas de un GeoPackage suelen ser tablas con campos distintos: unirlas
    deja muchos vacíos, así que ahí se empieza por la primera.
    """
    return extension(origen) != "gpkg" or len(info["capas"]) <= 1


def texto_listo(rutas):
    """Mensaje de una conversión de todo: cada archivo con su número de elementos.

    Un gpx va sin número: leer_cabecera() cuenta una sola de sus capas.
    """
    partes = []
    for ruta in rutas:
        n = None if ruta.suffix == ".gpx" else geo.leer_cabecera(ruta)["n"]
        cuenta = "" if n is None else f" ({n} elemento{'' if n == 1 else 's'})"
        partes.append(ruta.name + cuenta)
    return T["listo"].format(", ".join(partes))


def cabecera(origen, capa=None):
    """geo.leer_cabecera() de origen, con tipos como conjunto (None si está vacío).

    Claves: capas, capa, campos, tipos, crs, epsg, n; las tablas añaden xy,
    columnas_lon y columnas_lat. Un gpkg añade sin_crs, ver capa_sin_crs().
    """
    cargar_geophis()
    extension(origen)
    info = geo.leer_cabecera(origen, capa)
    info["tipos"] = set(info["tipos"]) if info["tipos"] else None
    info["sin_crs"] = capa_sin_crs(origen, info["capas"])
    return info


def capa_sin_crs(origen, capas):
    """Cabecera de la capa de un gpkg que decide el CRS al convertir todo, o None.

    Es la que no trae CRS, de preferencia una en metros: hace falta la zona UTM
    aunque la capa activa sí lo traiga. Los demás formatos con capas (kml, kmz,
    gpx) siempre están en WGS84. Sin extensión no hay nada que ubicar: es una
    tabla o una capa vacía.
    ponytail: abre el archivo una vez por capa, unos 30 ms cada una
    """
    en_grados_sin_crs = None
    if extension(origen) != "gpkg":
        return None
    for capa in capas:
        info = geo.leer_cabecera(origen, capa)
        if info["crs"] or info["extension"] is None:
            continue
        if not en_grados(info):
            return info
        en_grados_sin_crs = en_grados_sin_crs or info
    return en_grados_sin_crs


# Textos del menú de geometría por familia de entrada: cada opción dice qué le pasa.
ETIQUETAS = {
    "Point": {"sin_cambio": "Mantener puntos", "puntos_a_linea": "Unir en una línea",
              "puntos_a_poligono": "Unir en un polígono"},
    "LineString": {"sin_cambio": "Mantener líneas", "linea_a_poligono": "Cerrar como polígono",
                   "vertices_a_puntos": "Un punto por vértice",
                   "entidad_a_punto": "Un punto por línea"},
    "Polygon": {"sin_cambio": "Mantener polígonos", "poligono_a_linea": "Contorno como línea",
                "vertices_a_puntos": "Un punto por vértice",
                "entidad_a_punto": "Un punto por polígono"},
}
MIXTA = {"sin_cambio": "Mantener geometría", "vertices_a_puntos": "Un punto por vértice",
         "entidad_a_punto": "Un punto por entidad"}


def encaja_tipo(geometria, tipo):
    """Dice si el cambio de geometría tiene sentido para el tipo de salida."""
    sal = GEOM[geometria][1]
    if tipo in SAL_TABLA:  # solo se escribe la tabla; los puntos añaden X/Y
        return sal in (None, "Point")
    if tipo == "gpx":  # GPX no tiene polígonos
        return sal != "Polygon"
    return True


def opciones_geom(fams, tipo=None):
    """Menú de geometría para esta entrada y tipo de salida: {texto: clave de GEOM}.

    La primera opción mantiene la geometría, salvo polígonos a GPX: GPX no los
    admite, así que la primera es su contorno. Solo salen las opciones que
    encajan con la entrada y la salida, así que una sola opción significa que
    no hay nada que elegir.
    """
    # Una familia sin textos propios (GeometryCollection) se lee como mixta
    nombres = ETIQUETAS.get(next(iter(fams)), MIXTA) if fams and len(fams) == 1 else MIXTA
    # ponytail: una capa mixta con polígonos a GPX conserva "Mantener"; geophis avisa del contorno
    sin_cambio = not (tipo == "gpx" and fams == {"Polygon"})
    return {texto: g for g, texto in nombres.items()
            if (g == "sin_cambio" and sin_cambio)
            or (g != "sin_cambio" and fams and fams <= GEOM[g][0] and encaja_tipo(g, tipo))}


def aviso_tabla(tipos, geometria, tipo, textos_punto):
    """Aviso de la ventana cuando una tabla de salida pierde líneas o polígonos, si no None.

    exportar_tabla escribe solo los atributos: los puntos reciben X/Y en
    convertir(), cualquier otra forma se pierde. textos_punto son las opciones
    del menú que la pasan a puntos, sugeridas para conservar coordenadas.
    """
    if tipo not in SAL_TABLA:
        return None
    sal = GEOM[geometria][1]
    perdidas = ({sal} if sal else set(tipos or ())) - {"Point"}
    if not perdidas:
        return None
    nombres = {"LineString": "las líneas", "Polygon": "los polígonos"}
    formas = " y ".join(dict.fromkeys(nombres.get(f, "la geometría") for f in sorted(perdidas)))
    texto = f"la tabla lleva solo los atributos, sin la forma de {formas}"
    if textos_punto:
        texto += ". Para tener coordenadas, elige " + " o ".join(
            f'"{t}"' for t in textos_punto)
    return T["aviso"].format(texto)


def aviso_capas(info, tipo):
    """Aviso de la ventana cuando una tabla de salida deja capas fuera, si no None."""
    otras = len(info["capas"]) - 1
    if tipo not in SAL_TABLA or otras < 1:
        return None
    return T["aviso"].format(T["capas_fuera"].format(info["capa"], otras))


def en_grados(info, x=None, y=None):
    """True si la entrada trae coordenadas en el rango de lon/lat.

    Tablas: las columnas x e y elegidas (columnas_lon/columnas_lat de
    leer_cabecera). Capas: las cuatro esquinas de su extension.
    ponytail: solo revisa rangos, una malla local con valores pequeños también
    pasa; es el mismo criterio de leer_cabecera.
    """
    if "xy" in info:
        return (x != y and x in info.get("columnas_lon", ())
                and y in info.get("columnas_lat", ()))
    ext = info.get("extension")
    return ext is not None and all(abs(v) <= 180 for v in ext[::2]) and all(
        abs(v) <= 90 for v in ext[1::2])


# Menús de la zona UTM, para entradas sin CRS en metros
ZONAS = [str(z) for z in range(1, 61)]
HEMISFERIOS = ["Norte", "Sur"]
DATUMS = ["WGS84", "NAD27"]  # WGS84 primero: cubre también ITRF2008 de INEGI


def con_nad27(zona, hemisferio):
    """NAD27 UTM solo existe en el hemisferio norte, zonas 1 a 22 (EPSG 26701-26722)."""
    return hemisferio == "Norte" and int(zona) <= 22


def epsg_utm(zona, hemisferio, datum):
    """EPSG de una zona UTM; NAD27 donde no existe cae en WGS84."""
    if datum == "NAD27" and con_nad27(zona, hemisferio):
        return 26700 + int(zona)
    return (32600 if hemisferio == "Norte" else 32700) + int(zona)


def validar(info, carpeta, tipo, x=None, y=None):
    """Valida el formulario antes de convertir. Devuelve el error o None.

    Una tabla necesita x e y: geophis las deja en None si no las reconoce.

    Sin revisar que sea el mismo archivo: ruta_destino() nunca sobrescribe la
    entrada. X == Y lo revisa geophis, en español.
    """
    if info is None or carpeta is None or not tipo:
        return T["faltan_datos"]
    if "xy" in info and not (x and y):
        return T["faltan_xy"]
    if not os.path.isdir(carpeta) or not os.access(carpeta, os.W_OK):
        return T["carpeta_mala"]
    return None


# Avisos de geophis que le importan a quien convierte: se perdió algo de sus
# datos. Fragmento del aviso de geophis -> texto de la ventana. Cualquier otro
# aviso (nombres recortados, datum, GDAL) va al log.
# ponytail: se buscan por texto; si geophis cambia la frase el aviso va al log
# (test_avisos_que_importan_llegan lo detecta). Categorías en geophis si crecen.
IMPORTA = {
    "sin coordenada": "Algunas filas no tienen coordenadas y no salen en el mapa",
    "mezcla geometrías": "El archivo mezcla puntos, líneas o polígonos:"
                         " algunos programas solo muestran un tipo",
    "contorno como línea": "GPX no admite polígonos: se guardó su contorno como línea",
    "no son una línea y se omiten": "Se omitieron líneas con menos de dos puntos",
    "geometría; se descartan": "Algunos elementos no tienen geometría y no se guardaron",
    "defectuosas de origen": "Algunas formas ya venían defectuosas en el archivo original:"
                             " se guardaron sin corregir y pueden verse mal",
    "no traen elevación": "Algunos elementos no traen elevación y quedaron con 0",
    "columna 'geometry' del archivo se pierde": 'La columna "geometry" no se guardó:'
                                                " cámbiale el nombre en el archivo",
    "Excel no guarda zona horaria": "Las fechas se guardaron en Excel sin su zona horaria",
    "columna 'Z' se reemplaza": "La columna Z se reemplazó por la elevación de los puntos",
    "lo que cabe en una celda de Excel": "Algunos textos muy largos se cortaron:"
                                         " en CSV salen completos",
    "SHP corta el texto": "Algunos textos muy largos se cortaron: en GPKG salen completos",
    "GPX solo guarda": "GPX no admite todos los campos de tus datos: algunos no se guardaron",
    "WKT que no se puede leer": "Algunas filas traen una geometría que no se puede leer"
                                " y no salen en el mapa",
    "no tiene entidades": "El archivo no trae elementos",
    "no tiene filas": "El archivo no trae elementos",
    "estar en grados y": "Las coordenadas no encajan con el sistema usado:"
                         " revisa que caigan en su lugar",
    "no entran en ningún grupo": "Algunos puntos no tienen valor en el campo elegido"
                                 " y se omitieron",
    "vienen sin elevación": "Algunos puntos no traen elevación: el resultado se guardó sin ella",
    "ya quedaron escritos": "Antes del error se guardaron algunos archivos en la carpeta",
}


# Los de IMPORTA que nombran los campos. Si geophis cambia la forma de la lista
# sale el texto de IMPORTA, sin nombres.
CON_CAMPOS = {
    "SHP corta el texto": "Se cortaron textos muy largos en {}: en GPKG salen completos",
    "GPX solo guarda": "GPX no admite todos los campos. No se guardaron: {}",
}
# Un campo entre comillas en `['a', "l'b"].` o en `'a' (3 fila(s), hasta 300)`
CAMPO_CITADO = re.compile(r"""(['"])(.+?)\1(?=, |\]\.| \(\d+ fila)""")


def texto_aviso(clave, campos):
    """Texto de la ventana para un aviso de IMPORTA, con hasta 5 campos si los nombra."""
    if clave not in CON_CAMPOS or not campos:
        return IMPORTA[clave]
    resto = f" y {len(campos) - 5} más" if len(campos) > 5 else ""
    return CON_CAMPOS[clave].format(", ".join(campos[:5]) + resto)


def avisos_para_usuario(textos):
    """Separa la salida de geophis en (avisos para la ventana, resto para el log).

    Un aviso empieza en una línea sin sangría; las líneas con sangría
    (`   Haz: ...`) son suyas. Cada aviso que importa sale una sola vez; si
    nombra campos junta los de todos los archivos, y el original va también al log.
    """
    avisos, resto = {}, []  # avisos: clave de IMPORTA -> campos que nombra
    for texto in textos:
        for bloque in re.split(r"\n(?=\S)", texto.strip()):
            clave = next((k for k in IMPORTA if k in bloque), None)
            if bloque.strip() and (clave is None or clave in CON_CAMPOS):
                resto.append(bloque)
            if clave is not None:
                campos = avisos.setdefault(clave, [])
                if clave in CON_CAMPOS:
                    campos += [c for _, c in CAMPO_CITADO.findall(bloque) if c not in campos]
    return [texto_aviso(*a) for a in avisos.items()], resto


@contextlib.contextmanager
def capturar():
    """Junta lo que geophis imprime y avisa dentro del bloque, para avisos_para_usuario().

    Da una lista que al salir tiene el texto de stdout y el de cada warning,
    también si el bloque lanzó un error.
    ponytail: sys.stdout y los filtros de warnings son de todo el proceso, no
    del hilo. Sirve porque solo corre una tarea a la vez (ocupado); con tareas
    en paralelo, un proceso por tarea.
    """
    textos = []
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida), warnings.catch_warnings(record=True) as capturados:
        warnings.simplefilter("always")
        try:
            yield textos
        finally:
            textos += [salida.getvalue()] + [str(w.message) for w in capturados]


def para_usuario(texto):
    """Quita de un error de geophis lo que es para quien programa.

    geophis pone la pista de código en su propia línea `   Haz: ...` y abre
    cada aviso con la función que avisa (`Aviso guardar:`) y cada error con la
    que falló (`recortar:`). Sin ellas el mensaje se entiende igual.
    """
    lineas = [ln for ln in texto.split("\n") if not ln.lstrip().startswith("Haz:")]
    # El prefijo del error se quita primero: después `Aviso: ` también parecería uno
    texto = re.sub(r"^\w+: ", "", "\n".join(lineas), count=1)
    return re.sub(r"^Aviso \w+: ", "Aviso: ", texto, flags=re.MULTILINE)


ICONO = pathlib.Path(__file__).parent / "resources" / "icons" / "nahual-256.png"


def ajustes():
    """Últimas opciones del usuario, en un INI de su carpeta de usuario.

    En Windows: %APPDATA%/dev.antruc/Nahual.ini; en Linux:
    ~/.config/dev.antruc/Nahual.ini. INI y no el registro: se lee
    como texto y se borra sin tocar el registro.
    """
    return QSettings(QSettings.IniFormat, QSettings.UserScope, "dev.antruc", "Nahual")


# Icono de la franja de estado por tipo. Sin colores: el icono basta y sigue el tema.
ICONOS_FRANJA = {"error": "✕", "ok": "✓", "aviso": "!"}  # aviso: Listo, pero se perdió algo


def partible(ruta):
    """Texto de ruta que QLabel puede partir en varias líneas.

    Un espacio de ancho cero tras cada separador da a word wrap dónde cortar.
    """
    return re.sub(r"([\\/])", "\\1\u200b", str(ruta))


def rehacer(layout):
    """Vuelve a medir layout y sus sublayouts.

    Un hijo que se muestra o cambia de texto antes de que la ventana esté en
    pantalla deja medidas viejas en caché; activate() las borra en cascada.
    """
    layout.invalidate()
    layout.activate()


MARGEN_ALTO = 16  # px libres bajo la última fila al abrir


class Puente(QObject):
    """Lleva funciones del hilo de trabajo al hilo principal."""

    llamada = Signal(object)


class Nahual(QMainWindow):
    """Ventana principal: elegir entrada, tipo de salida, geometría y carpeta, convertir.

    Leer la cabecera de la entrada y convertir corren en un hilo aparte para
    que la ventana siga respondiendo. El hilo nunca toca los controles
    directamente: cada cambio de la interfaz va al hilo principal con ui().
    """

    def __init__(self):
        super().__init__()
        self.ruta_entrada = None
        self.ruta_carpeta = None
        self.carpeta_elegida = False  # True cuando el usuario eligió una carpeta
        self.ultimo_destino = None  # archivo escrito por la última conversión
        self.info = None  # cabecera() del archivo de entrada
        self.ocupado = False
        self.llenando = False  # True mientras mostrar_cabecera() rellena los menús
        self.hay_todo = False  # True si la primera opción del menú de capa es "Todo"
        self.todo_elegido = None  # lo que eligió el usuario; None: todo_por_defecto()
        # Clave de GEOM que eligió el usuario, aquí o en la última conversión. La que
        # impone el formato de salida (polígonos a GPX) no cuenta
        self.geom_elegida = "sin_cambio"

        # El receptor vive en el hilo principal, así que una emisión del hilo
        # de trabajo se encola ahí
        self.puente = Puente()
        self.puente.llamada.connect(lambda fn: fn())

        def campo(texto, control, ancho):
            """Etiqueta + control en un contenedor, para que se oculten juntos."""
            control.setFixedWidth(ancho)
            caja = QWidget()
            lay = QHBoxLayout(caja)
            lay.setContentsMargins(0, 0, 10, 0)
            etiqueta = QLabel(texto)
            etiqueta.setBuddy(control)  # el lector de pantalla toma de ahí el nombre
            lay.addWidget(etiqueta)
            lay.addWidget(control)
            return caja

        def fila(*hijos, estirar=True):
            lay = QHBoxLayout()
            for hijo in hijos:
                lay.addWidget(hijo)
            if estirar:
                lay.addStretch()
            else:  # el último hijo, una etiqueta, toma el espacio sobrante
                lay.setStretch(len(hijos) - 1, 1)
            return lay

        def combo(al_cambiar=None, opciones=()):
            caja = QComboBox()
            caja.addItems(list(opciones))
            if al_cambiar:
                caja.currentTextChanged.connect(al_cambiar)
            return caja

        self.etiqueta_entrada = QLabel(T["pista_entrada"])
        self.etiqueta_carpeta = QLabel(T["pista_carpeta"])
        # Las rutas largas no ensanchan la ventana: bajan de línea, como los avisos
        # La política nueva lleva heightForWidth: sin él alto_justo() da -1 sin la franja
        politica = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        politica.setHeightForWidth(True)
        for etiqueta in (self.etiqueta_entrada, self.etiqueta_carpeta):
            etiqueta.setWordWrap(True)
            etiqueta.setSizePolicy(politica)
        # Franja de estado: icono, mensaje y, tras una conversión correcta, Abrir carpeta
        self.estado, self.avisos = "", []
        self.franja = QFrame()
        self.icono_estado = QLabel()
        self.icono_estado.setStyleSheet("font-weight: bold")
        self.etiqueta_estado = QLabel()
        self.etiqueta_estado.setWordWrap(True)
        self.boton_abrir = QPushButton(T["abrir"])
        self.boton_abrir.clicked.connect(self.abrir_carpeta)
        lay = QHBoxLayout(self.franja)
        lay.setContentsMargins(10, 6, 6, 6)
        lay.addWidget(self.icono_estado)
        lay.addWidget(self.etiqueta_estado, 1)
        lay.addWidget(self.boton_abrir)

        self.boton_entrada = QPushButton(T["entrada"])
        self.boton_entrada.clicked.connect(self.elegir_entrada)
        self.boton_carpeta = QPushButton(T["carpeta"])
        self.boton_carpeta.clicked.connect(self.elegir_carpeta)
        self.boton_convertir = QPushButton(T["convertir"])
        self.boton_convertir.clicked.connect(self.al_convertir)

        # Opciones de entrada, las llena mostrar_cabecera()
        self.sel_capa = combo(self.al_cambiar_capa)
        self.sel_x = combo(self.actualizar_campos)
        self.sel_y = combo(self.actualizar_campos)
        for caja in (self.sel_x, self.sel_y):  # vacías si geophis no reconoce la columna
            caja.setPlaceholderText("Elige...")
        # Zona UTM para entradas sin CRS en metros. Escribir "13" en la zona salta a ella.
        self.sel_zona = combo(self.actualizar_campos, ZONAS)
        self.sel_hemisferio = combo(self.actualizar_campos, HEMISFERIOS)
        self.sel_datum = combo(opciones=DATUMS)
        self.sel_hemisferio.setAccessibleName("Hemisferio")
        self.sel_datum.setAccessibleName("Datum")
        self.caja_capa = campo(T["capa"], self.sel_capa, 190)
        self.caja_x = campo(T["x"], self.sel_x, 110)
        self.caja_y = campo(T["y"], self.sel_y, 110)
        self.caja_zona = campo(T["zona"], self.sel_zona, 55)
        self.caja_zona.layout().addWidget(self.sel_hemisferio)
        self.caja_zona.layout().addWidget(self.sel_datum)

        # Tipo de salida y cambio de geometría
        # Vacío hasta que el usuario elige: los campos extra lo esperan
        self.sel_tipo = combo(opciones=SAL_EXT)
        self.sel_tipo.setPlaceholderText("Elige...")
        self.sel_tipo.setCurrentIndex(-1)
        # Texto del menú de geometría -> clave de GEOM, lo pone mostrar_cabecera()
        self.mapa_geom = {}
        self.sel_geom = combo(self.al_cambiar_geom)
        self.sel_campo = combo()
        self.sel_forma = combo(self.actualizar_campos, FORMAS)
        self.sel_orden = combo()
        self.caja_campo = campo(T["campo"], self.sel_campo, 130)
        self.caja_forma = campo(T["forma"], self.sel_forma, 100)
        self.caja_orden = campo(T["orden"], self.sel_orden, 130)
        self.caja_geom = campo(T["geometria"], self.sel_geom, 170)
        # Aviso de tabla sin forma: sale al elegir, antes de convertir
        self.etiqueta_aviso = QLabel()
        self.etiqueta_aviso.setWordWrap(True)
        # Nombre real de la salida cuando el natural ya existe: Nahual nunca sobrescribe
        self.etiqueta_destino = QLabel()
        self.etiqueta_destino.setWordWrap(True)
        # Llevan nombres que vienen del archivo: como HTML, una capa llamada
        # `<img src=...>` cargaría esa imagen del disco
        for etiqueta in (self.etiqueta_entrada, self.etiqueta_carpeta, self.etiqueta_estado,
                         self.etiqueta_aviso, self.etiqueta_destino):
            etiqueta.setTextFormat(Qt.PlainText)

        # Controles desactivados mientras corre una tarea
        self.controles = [
            self.boton_entrada, self.boton_carpeta, self.boton_convertir,
            self.sel_capa, self.sel_x, self.sel_y, self.sel_zona,
            self.sel_hemisferio, self.sel_datum,
            self.sel_tipo, self.sel_geom, self.sel_campo, self.sel_forma,
            self.sel_orden,
        ]
        self.sel_tipo.currentTextChanged.connect(self.al_cambiar_tipo)

        # Indeterminada: una llamada a geophis es un solo paso sin progreso
        self.progreso = QProgressBar()
        self.progreso.setRange(0, 0)

        # Los controles ocultos liberan su espacio; una fila vacía no ocupa nada
        principal = QVBoxLayout()
        principal.setSpacing(10)  # aire entre filas: el valor de Qt se ve pegado
        principal.addLayout(fila(self.boton_entrada, self.etiqueta_entrada, estirar=False))
        principal.addLayout(fila(self.caja_capa, self.caja_x, self.caja_y, self.caja_zona))
        principal.addLayout(fila(campo(T["salida_como"], self.sel_tipo, 80), self.caja_geom))
        principal.addLayout(fila(self.caja_campo, self.caja_forma, self.caja_orden))
        principal.addWidget(self.etiqueta_aviso)
        principal.addLayout(fila(self.boton_carpeta, self.etiqueta_carpeta, estirar=False))
        principal.addWidget(self.etiqueta_destino)
        principal.addWidget(self.boton_convertir)
        principal.addWidget(self.progreso)
        principal.addWidget(self.franja)
        principal.addStretch()  # mantiene las filas arriba
        central = QWidget()
        central.setLayout(principal)
        self.setCentralWidget(central)

        for control in (self.franja, self.boton_abrir, self.progreso):
            control.setVisible(False)
        self.restaurar_opciones()
        self.actualizar_campos()
        self.setWindowTitle("Nahual")
        self.setWindowIcon(QIcon(str(ICONO)))
        self.setAcceptDrops(True)
        self.iniciar(T["cargando"], self.tarea_cargar)
        self.ajustar_tamano(principal)
        self.show()

    def ajustar_tamano(self, principal):
        """Ajusta la ventana a lo que se ve al abrir, más la geometría y un margen.

        Así elegir una entrada no hace crecer la ventana. Se mide con la
        franja de Cargando y el menú de geometría visibles; un aviso o la
        franja larga la alargan con crecer(). actualizar_campos() vuelve a
        ocultar lo que no aplica.
        """
        self.caja_geom.setVisible(True)
        rehacer(principal)
        ancho = principal.sizeHint().width()
        self.resize(ancho, principal.totalHeightForWidth(ancho) + MARGEN_ALTO)
        self.actualizar_campos()

    def alto_justo(self):
        """Alto que ocupa lo visible con el ancho actual, sin espacio de sobra."""
        principal = self.centralWidget().layout()
        rehacer(principal)
        # El mínimo de la ventana se recalcula en el bucle de eventos: hasta
        # entonces guarda el de la barra y la franja ya ocultas y resize() lo respeta
        rehacer(self.layout())
        return principal.totalHeightForWidth(self.width())

    def crecer(self):
        """Alarga la ventana si el texto envuelto ya no cabe; nunca la encoge.

        Una ventana con heightForWidth no se alarga sola: el texto se recortaría.
        """
        alto = self.alto_justo()
        if alto > self.height():
            self.resize(self.width(), alto)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and not self.ocupado:
            event.acceptProposedAction()

    def closeEvent(self, event):
        """Pregunta antes de cerrar a media conversión: el hilo daemon muere con
        la ventana y puede dejar el archivo de salida a medio escribir. Cargar y
        leer la cabecera no escriben nada, así que cierran sin preguntar.
        """
        convirtiendo = self.ocupado and self.estado == T["convirtiendo"]
        if convirtiendo and QMessageBox.warning(
            self, "Nahual", T["salir_en_curso"],
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            event.ignore()

    def dropEvent(self, event):
        self.al_soltar([u.toLocalFile() for u in event.mimeData().urls()])

    def tarea_cargar(self):
        """Hilo de trabajo: importa geophis con la ventana ya en pantalla."""
        cargar_geophis()
        return ""

    def poner_estado(self, mensaje, avisos=()):
        """Muestra mensaje en la franja de estado, con los avisos debajo.

        Los errores llevan ✕, "Listo" ✓ con Abrir carpeta dentro, o ! si hay
        avisos (se perdió algo de los datos); lo demás es texto simple. Vacío
        oculta la franja. estado guarda solo el mensaje.
        """
        self.estado, self.avisos = mensaje, list(avisos)
        clase = "error" if mensaje.startswith("Error") else (
            ("aviso" if avisos else "ok") if mensaje.startswith("Listo") else None)
        self.etiqueta_estado.setText("\n".join([mensaje.removeprefix("Error: "), *avisos]))
        self.icono_estado.setText(ICONOS_FRANJA.get(clase, ""))
        self.icono_estado.setVisible(clase is not None)
        self.franja.setVisible(bool(mensaje))
        self.crecer()

    def al_soltar(self, rutas):
        """Usa como entrada un archivo soltado en la ventana."""
        if self.ocupado:
            return
        ruta = elegir_archivo(rutas)
        if ruta is None:
            self.poner_estado(T["uno_solo"])
            return
        self.poner_entrada(ruta)

    def poner_entrada(self, ruta):
        """Fija el archivo a convertir, lo muestra y lee su cabecera."""
        self.ruta_entrada = ruta
        self.todo_elegido = None
        self.etiqueta_entrada.setText(partible(ruta))
        if not self.carpeta_elegida:  # por defecto: escribir junto a la entrada
            self.poner_carpeta(ruta.parent)
        self.leer_cabecera(ruta)

    def al_cambiar_capa(self, valor):
        """Vuelve a leer la cabecera cuando el usuario elige otra capa, no con "Todo"."""
        if self.llenando or self.info is None or valor == "":
            return
        self.todo_elegido = self.es_todo()
        if self.todo_elegido or valor == self.info["capa"]:
            self.actualizar_campos()
            return
        self.leer_cabecera(self.ruta_entrada, valor)

    def leer_cabecera(self, ruta, capa=None):
        """Bloquea la interfaz y lee la cabecera de la entrada en el hilo de trabajo."""
        self.info = None
        self.actualizar_campos()
        pista = "" if self.sel_tipo.currentText() else T["elige_tipo"]
        self.iniciar(T["leyendo"], self.tarea_cabecera, ruta, capa, pista)

    def tarea_cabecera(self, ruta, capa, pista):
        """Hilo de trabajo: lee la cabecera y llena los menús.

        Devuelve pista como mensaje de estado: lo que el usuario hace después.
        """
        info = cabecera(ruta, capa)
        self.ui(self.mostrar_cabecera, info)
        return pista

    def al_cambiar_tipo(self, _=None):
        """Ajusta los menús de capa y geometría y los campos al nuevo tipo de salida."""
        if self.info is not None:
            self.llenar_capa()
            self.llenar_geom()
        self.actualizar_campos()
        if not self.ocupado:
            self.activar_controles(True)
            if self.estado == T["elige_tipo"]:
                self.poner_estado("")

    def al_cambiar_geom(self, _=None):
        """Guarda la geometría que elige el usuario, no la que pone llenar_geom()."""
        if self.llenando:
            return
        self.geom_elegida = self.clave_geom()
        self.actualizar_campos()

    def llenar(self, caja, opciones, valor=None):
        """Reemplaza las opciones de un combo y selecciona valor si se da."""
        caja.clear()
        caja.addItems(list(opciones))
        if valor is not None:
            caja.setCurrentText(valor)

    def llenar_capa(self):
        """Llena el menú de capa, con "Todo" al principio si la salida lo admite."""
        info, tipo = self.info, self.sel_tipo.currentText()
        self.hay_todo = ofrece_todo(info, tipo)
        capas, elegida = info["capas"], info["capa"]
        if self.hay_todo:
            # Una sola capa mixta no viene en capas: va aquí para poder cambiar su geometría
            capas = [T["todo_gpx" if tipo == "gpx" else "todo"], *(capas or [elegida])]
            todo = self.todo_elegido
            if todo is None:
                todo = todo_por_defecto(self.ruta_entrada, info)
            if todo:
                elegida = capas[0]
        self.llenando = True
        try:
            self.llenar(self.sel_capa, capas, elegida)
        finally:
            self.llenando = False

    def es_todo(self):
        """True si se van a convertir todas las capas, un archivo por tipo."""
        return self.hay_todo and self.sel_capa.currentIndex() == 0

    def llenar_geom(self):
        """Llena el menú de geometría para la entrada y la salida, conservando la elección."""
        tipos = self.info["tipos"]
        if self.geom_elegida not in opciones_geom(tipos).values():  # no encaja con la entrada
            self.geom_elegida = "sin_cambio"
        self.llenando = True
        try:
            self.mapa_geom = opciones_geom(tipos, self.sel_tipo.currentText())
            textos = {g: texto for texto, g in self.mapa_geom.items()}
            self.llenar(self.sel_geom, self.mapa_geom,
                        textos.get(self.geom_elegida, next(iter(self.mapa_geom))))
        finally:
            self.llenando = False

    def mostrar_cabecera(self, info):
        """Llena los menús según cabecera() y muestra los campos que aplican."""
        self.llenando = True
        try:
            self.info = info
            cols = info["campos"]
            # X/Y solo en tablas: en una capa el menú oculto quedaría en el
            # primer campo y geophis la leería como tabla
            cols_xy = cols if "xy" in info else []
            x, y = info["xy"] if cols_xy else (None, None)
            for caja, col in ((self.sel_x, x), (self.sel_y, y)):
                self.llenar(caja, cols_xy, col)
                if col is None:  # sin esto Qt deja elegida la primera, que suele ser `id`
                    caja.setCurrentIndex(-1)
            self.llenar(self.sel_campo, [T["sin_grupo"], *cols])
            self.llenar(self.sel_orden, [T["sin_orden"], *cols])
        finally:
            self.llenando = False
        self.llenar_capa()
        self.llenar_geom()
        self.actualizar_campos()

    def actualizar_campos(self, _=None):
        """Muestra solo los campos que aplican a la entrada y a la geometría."""
        # Nada extra hasta que hay entrada y tipo de salida
        info = self.info if self.info and self.sel_tipo.currentText() else {}
        tabla = "xy" in info
        geom = self.clave_geom()
        visibles = {
            self.caja_capa: bool(info) and self.sel_capa.count() > 1,
            self.caja_x: tabla,
            self.caja_y: tabla,
            self.caja_zona: bool(info) and not self.info_crs()["crs"]
            and not self.entrada_en_grados(),
            self.caja_geom: bool(info) and len(self.mapa_geom) > 1 and not self.es_todo(),
            self.caja_campo: bool(info.get("campos"))
            and geom in ("puntos_a_linea", "puntos_a_poligono"),
            self.caja_forma: bool(info) and geom == "puntos_a_poligono",
            self.caja_orden: bool(info.get("campos")) and self.usa_orden(),
        }
        for control, visible in visibles.items():
            control.setVisible(visible)
        self.sel_datum.setVisible(con_nad27(self.sel_zona.currentText(),
                                            self.sel_hemisferio.currentText()))
        avisos = [a for a in (
            aviso_tabla(info["tipos"], geom, self.sel_tipo.currentText(),
                        [texto for texto, g in self.mapa_geom.items() if GEOM[g][1] == "Point"]),
            aviso_capas(info, self.sel_tipo.currentText()),
        ) if a] if info else []
        self.etiqueta_aviso.setText("\n".join(avisos))
        self.etiqueta_aviso.setVisible(bool(avisos))
        destino = info and self.ruta_carpeta and aviso_destino(
            self.ruta_entrada, self.ruta_carpeta, self.sel_tipo.currentText(), self.es_todo())
        self.etiqueta_destino.setText(destino or "")
        self.etiqueta_destino.setVisible(bool(destino))
        self.crecer()

    def usa_orden(self):
        """True si el cambio de geometría sigue el orden de las filas."""
        geom = self.clave_geom()
        return geom == "puntos_a_linea" or (
            geom == "puntos_a_poligono" and FORMAS[self.sel_forma.currentText()] == "orden")

    def clave_geom(self):
        """Clave de GEOM de la opción elegida en el menú; "Todo" no cambia la geometría."""
        if self.es_todo():
            return "sin_cambio"
        return self.mapa_geom.get(self.sel_geom.currentText(), "sin_cambio")

    def info_crs(self):
        """Cabecera que decide el CRS: con "Todo", la de la capa que no lo trae, si hay."""
        info = self.info or {}
        return (self.es_todo() and info.get("sin_crs")) or info

    def entrada_en_grados(self):
        """True si la entrada tiene valores lon/lat (en tablas, en las X/Y elegidas)."""
        return en_grados(self.info_crs(), self.sel_x.currentText(),
                         self.sel_y.currentText())

    def epsg_entrada(self):
        """EPSG para cargar la entrada: None si trae CRS, 4326 en grados, si no la zona UTM."""
        if self.info is None or self.info_crs()["crs"]:
            return None
        if self.entrada_en_grados():
            return 4326
        return epsg_utm(self.sel_zona.currentText(), self.sel_hemisferio.currentText(),
                        self.sel_datum.currentText())

    def al_convertir(self):
        """Atiende el botón Convertir: valida, bloquea la interfaz e inicia el hilo.

        Corre en el hilo principal.
        """
        if self.ocupado:
            return
        tipo = self.sel_tipo.currentText()
        x, y = self.sel_x.currentText() or None, self.sel_y.currentText() or None
        error = validar(self.info, self.ruta_carpeta, tipo, x, y)
        if error:
            self.poner_estado(error)
            return
        if self.es_todo():
            self.iniciar(T["convirtiendo"], self.tarea_todo, self.ruta_entrada,
                         self.ruta_carpeta, tipo, self.epsg_entrada())
            return
        campo, orden = self.sel_campo.currentText(), self.sel_orden.currentText()
        opciones = {
            "geometria": self.clave_geom(),
            "capa": self.info["capa"],
            "x": x,
            "y": y,
            "epsg": self.epsg_entrada(),
            "campo": None if campo in ("", T["sin_grupo"]) else campo,
            "forma": FORMAS[self.sel_forma.currentText()],
            # Oculto no aplica: ordenaría las filas sin que el usuario lo vea
            "orden": orden if self.usa_orden() and orden not in ("", T["sin_orden"]) else None,
        }
        self.iniciar(T["convirtiendo"], self.tarea_convertir, self.ruta_entrada,
                     self.ruta_carpeta, tipo, opciones)

    def tarea_convertir(self, origen, carpeta, tipo, opciones):
        """Hilo de trabajo: convierte el archivo de entrada y devuelve el mensaje de estado."""
        self.ultimo_destino = convertir(origen, carpeta, tipo, **opciones)
        return T["listo"].format(self.ultimo_destino.name)

    def tarea_todo(self, origen, carpeta, tipo, epsg):
        """Hilo de trabajo: convierte todas las capas y devuelve el mensaje de estado."""
        rutas = convertir_todo(origen, carpeta, tipo, epsg)
        self.ultimo_destino = rutas[0]
        return texto_listo(rutas)

    def iniciar(self, mensaje, tarea, *args):
        """Bloquea la interfaz y corre tarea(*args) en un hilo daemon."""
        self.ocupado = True
        self.activar_controles(False)
        self.ultimo_destino = None
        self.boton_abrir.setVisible(False)
        self.progreso.setVisible(True)
        self.poner_estado(mensaje)  # al final: crecer() mide la franja ya armada
        # Daemon: el hilo muere con la app si se cierra la ventana a media tarea
        threading.Thread(target=self.trabajar, args=(tarea, *args), daemon=True).start()

    def trabajar(self, tarea, *args):
        """Hilo de trabajo: corre tarea y llama a terminar() con su mensaje y avisos.

        tarea devuelve el mensaje de estado. geophis imprime avisos en stdout y
        reemite con warnings.warn los avisos de GDAL sin traducir: los que dicen
        que se perdió algo van a la franja, el resto a stderr (el log de
        Briefcase). Toda salida llama a terminar(), así la interfaz nunca queda
        bloqueada.
        """
        with capturar() as textos:
            try:
                mensaje = tarea(*args)
            except (ValueError, OSError, MemoryError) as e:
                # geophis los lanza con un mensaje en español pensado para el usuario.
                # La causa en inglés (e.original) solo va al log de Briefcase.
                mensaje = f"Error: {para_usuario(str(e))}"
                if sys.stderr and getattr(e, "original", None) is not None:
                    print(repr(e.original), file=sys.stderr)
            except Exception:  # noqa: BLE001, ninguna falla cierra la app
                # El traceback no le sirve al usuario: va a stderr (el log de
                # Briefcase). Sin consola, stderr puede ser None.
                mensaje = T["fallo"]
                if sys.stderr:
                    traceback.print_exc()
        avisos, resto = avisos_para_usuario(textos)
        if resto and sys.stderr:
            print("\n".join(resto), file=sys.stderr)
        self.ui(self.terminar, mensaje, avisos)

    def ui(self, fn, *args):
        """Corre fn(*args) en el hilo principal. Seguro desde cualquier hilo."""
        self.puente.llamada.emit(functools.partial(fn, *args))

    def terminar(self, mensaje, avisos=()):
        """Termina una tarea: muestra el mensaje y los avisos, y desbloquea la interfaz."""
        cargando = self.estado == T["cargando"]
        self.ocupado = False
        self.progreso.setVisible(False)
        self.activar_controles(True)
        self.boton_abrir.setVisible(self.ultimo_destino is not None)
        self.poner_estado(mensaje, avisos)  # al final: crecer() mide la franja ya armada
        if cargando:  # sin barra ni franja de Cargando sobra ese espacio; luego crece sola
            self.resize(self.width(), self.alto_justo())
        if self.ultimo_destino is not None:
            self.guardar_opciones()
            self.actualizar_campos()  # el archivo recién escrito ocupa su nombre

    def guardar_opciones(self):
        """Guarda las opciones de una conversión correcta para la próxima vez.

        Solo lo que no depende del archivo y se corrige fácil: la capa, X/Y
        y los campos no se guardan, y la carpeta de salida solo sirve de
        inicio para los diálogos. La zona UTM se guarda: un usuario suele
        trabajar siempre en la misma.
        """
        s = ajustes()
        s.setValue("zona", self.sel_zona.currentText())
        s.setValue("hemisferio", self.sel_hemisferio.currentText())
        s.setValue("datum", self.sel_datum.currentText())
        s.setValue("tipo", self.sel_tipo.currentText())
        s.setValue("geometria", self.geom_elegida)
        s.setValue("forma", FORMAS[self.sel_forma.currentText()])
        s.setValue("carpeta_entrada", str(self.ruta_entrada.parent))
        s.setValue("carpeta_salida", str(self.ruta_carpeta))

    def restaurar_opciones(self):
        """Pone las opciones de la última conversión correcta.

        Un valor que ya no está en el menú no cambia nada: setCurrentText lo
        ignora en un combo no editable.
        """
        s = ajustes()
        self.sel_tipo.setCurrentText(s.value("tipo", ""))
        self.geom_elegida = s.value("geometria", "sin_cambio")
        formas = {v: texto for texto, v in FORMAS.items()}
        self.sel_forma.setCurrentText(formas.get(s.value("forma"), ""))
        self.sel_zona.setCurrentText(s.value("zona", "13"))
        self.sel_hemisferio.setCurrentText(s.value("hemisferio", "Norte"))
        self.sel_datum.setCurrentText(s.value("datum", "WGS84"))

    def activar_controles(self, activo):
        """Activa o desactiva todos los controles de entrada y el botón Convertir."""
        for control in self.controles:
            control.setEnabled(activo)
        # Convertir solo con una entrada legible, una carpeta y un tipo de salida
        self.boton_convertir.setEnabled(
            activo and self.info is not None and self.ruta_carpeta is not None
            and bool(self.sel_tipo.currentText())
        )

    def abrir_carpeta(self):
        """Atiende el botón Abrir carpeta: muestra la carpeta del archivo convertido."""
        if self.ultimo_destino is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ultimo_destino.parent)))

    def elegir_entrada(self):
        """Atiende el botón Entrada: elige el archivo a convertir."""
        patrones = " ".join(f"*.{e}" for e in sorted(ENT_EXT))
        ruta, _ = QFileDialog.getOpenFileName(
            self, T["dialogo_entrada"], ajustes().value("carpeta_entrada", ""),
            f"Archivos SIG ({patrones})",
        )
        if ruta:
            self.poner_entrada(pathlib.Path(ruta))

    def elegir_carpeta(self):
        """Atiende el botón Carpeta: elige la carpeta del archivo convertido."""
        ruta = QFileDialog.getExistingDirectory(
            self, T["dialogo_carpeta"], ajustes().value("carpeta_salida", ""))
        if ruta:
            self.carpeta_elegida = True
            self.poner_carpeta(pathlib.Path(ruta))

    def poner_carpeta(self, ruta):
        """Fija la carpeta a la que va el archivo convertido."""
        self.ruta_carpeta = ruta
        self.etiqueta_carpeta.setText(partible(ruta))
        self.activar_controles(not self.ocupado)
        self.actualizar_campos()


def main():
    """Punto de entrada que usan Briefcase y __main__.py."""
    # Linux asocia la ventana con su archivo .desktop por este nombre (WMClass)
    QApplication.setApplicationName("Nahual")
    app = QApplication(sys.argv)
    # Mismo aspecto en Windows y Linux; sigue el tema claro/oscuro del sistema
    app.setStyle("Fusion")
    # El tema de Linux (GTK, KDE) da a QComboBox su propia paleta, con texto gris
    # aunque esté activo. Los combos usan la de toda la app, como los botones.
    # ponytail: si el tema cambia con la app abierta, Qt vuelve a poner la del tema
    app.setPalette(app.palette(), "QComboBox")
    ventana = Nahual()  # noqa: F841, se mantiene viva hasta que exec() regresa
    sys.exit(app.exec())
