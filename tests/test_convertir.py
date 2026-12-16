"""convertir(): una prueba por fila de geometría más casos de punta a punta."""

import geopandas as gpd
import geophis as geo
import pandas as pd
import pytest
from shapely.geometry import LineString, MultiPoint, Point, Polygon

from nahual.app import (
    GEOM,
    HERMANOS_SHP,
    IMPORTA,
    T,
    aviso_destino,
    aviso_tabla,
    avisos_para_usuario,
    cabecera,
    capturar,
    convertir,
    en_grados,
    epsg_utm,
    opciones_geom,
    para_usuario,
    ruta_destino,
    validar,
)

CRS = 32613  # UTM 13N, metros
XY = [(500000, 2300000), (500100, 2300000), (500100, 2300100), (500000, 2300100)]


def capa_prueba(tmp_path, tipo):
    """Escribe una capa chica de puntos, líneas o polígonos y devuelve su ruta."""
    geoms = {
        "Point": [Point(p) for p in XY],
        "LineString": [LineString(XY)],
        "Polygon": [Polygon(XY)],
    }[tipo]
    gdf = gpd.GeoDataFrame({"grupo": ["a"] * len(geoms)}, geometry=geoms, crs=CRS)
    ruta = tmp_path / f"{tipo}.geojson"
    gdf.to_file(ruta)
    return ruta


def familias(gdf):
    """Conjunto de familias de geometría en gdf: Point, LineString, Polygon."""
    return set(gdf.geom_type.dropna().str.replace("Multi", "", regex=False))


# Familia de entrada y familia de salida esperada para cada opción de geometría.
FILAS = {
    "sin_cambio": ("Polygon", {"Polygon"}),
    "puntos_a_linea": ("Point", {"LineString"}),
    "puntos_a_poligono": ("Point", {"Polygon"}),
    "linea_a_poligono": ("LineString", {"Polygon"}),
    "poligono_a_linea": ("Polygon", {"LineString"}),
    "entidad_a_punto": ("LineString", {"Point"}),
    "vertices_a_puntos": ("Polygon", {"Point"}),
}


def test_filas_cubren_tabla_geom():
    assert FILAS.keys() == GEOM.keys()


@pytest.mark.parametrize("geom", FILAS)
def test_filas_de_geometria(tmp_path, geom):
    tipo, esperado = FILAS[geom]
    salida = convertir(capa_prueba(tmp_path, tipo), tmp_path, "gpkg", geom, campo="grupo")
    assert familias(geo.cargar(salida)) == esperado


@pytest.mark.parametrize("forma", ["orden", "convexa", "concava"])
def test_excel_a_poligono_kmz(tmp_path, forma):
    origen = tmp_path / "puntos.xlsx"
    pd.DataFrame(XY, columns=["este", "norte"]).to_excel(origen, index=False)
    salida = convertir(origen, tmp_path, "kmz", "puntos_a_poligono", x="este", y="norte",
                  epsg=CRS, forma=forma)
    assert salida.name == "puntos.kmz"
    assert familias(geo.cargar(salida)) == {"Polygon"}


def test_csv_en_grados_a_concava(tmp_path):
    # Una C en lon/lat: la cóncava se calcula en UTM, vuelve a grados y sigue la entrada
    pts = [(-104.66, 24.02), (-104.65, 24.02), (-104.65, 24.03), (-104.655, 24.025),
           (-104.66, 24.03), (-104.6575, 24.0225)]
    origen = tmp_path / "puntos.csv"
    pd.DataFrame(pts, columns=["lon", "lat"]).to_csv(origen, index=False)
    vertices = {}
    for forma in ("convexa", "concava"):
        salida = convertir(origen, tmp_path / forma, "geojson", "puntos_a_poligono",
                           x="lon", y="lat", epsg=4326, forma=forma)
        pol = geo.cargar(salida)
        assert pol.crs.to_epsg() == 4326 and pol.geometry.iloc[0].is_valid
        vertices[forma] = len(pol.geometry.iloc[0].exterior.coords)
    assert vertices["concava"] > vertices["convexa"]  # se ciñe a la C, no la cubre


def test_ordenar_por_columna_antes_de_unir(tmp_path):
    origen = tmp_path / "puntos.csv"
    # filas revueltas; num da el recorrido 0-1-2-3 de XY
    pd.DataFrame({"num": [2, 0, 3, 1], "x": [XY[i][0] for i in (2, 0, 3, 1)],
                  "y": [XY[i][1] for i in (2, 0, 3, 1)]}).to_csv(origen, index=False)
    salida = convertir(origen, tmp_path, "gpkg", "puntos_a_linea", x="x", y="y",
                       epsg=CRS, orden="num")
    assert list(geo.cargar(salida).geometry.iloc[0].coords) == XY


def test_ordenar_columna_mezclada_falla_en_espanol(tmp_path):
    # en Excel una celda numérica y una de texto llegan mezcladas a la columna
    origen = tmp_path / "mezcla.xlsx"
    pd.DataFrame({"num": [1, "b"], "x": [0, 1], "y": [0, 1]}).to_excel(origen, index=False)
    with pytest.raises(ValueError, match="mezcla números y texto"):
        convertir(origen, tmp_path, "gpkg", "puntos_a_linea", x="x", y="y", epsg=CRS,
                  orden="num")


def test_gpx_a_shp(tmp_path):
    origen = tmp_path / "ruta.gpx"
    geo.guardar(geo.cargar(capa_prueba(tmp_path, "LineString")), origen)
    salida = convertir(origen, tmp_path, "shp")
    assert familias(geo.cargar(salida)) == {"LineString"}


def test_poligono_a_xlsx_solo_tabla(tmp_path):
    salida = convertir(capa_prueba(tmp_path, "Polygon"), tmp_path, "xlsx")
    assert list(pd.read_excel(salida).columns) == ["grupo"]


def test_puntos_a_csv_con_xy(tmp_path):
    salida = convertir(capa_prueba(tmp_path, "Point"), tmp_path, "csv")
    assert {"X", "Y"} <= set(pd.read_csv(salida).columns)


def test_geometria_que_no_encaja_falla(tmp_path):
    # geophis la rechaza, en español
    with pytest.raises(ValueError, match="Polygon"):
        convertir(capa_prueba(tmp_path, "Polygon"), tmp_path, "gpkg", "puntos_a_linea")


def test_errores_de_geophis_llegan_en_espanol(tmp_path):
    """Entrada corrupta, X == Y y un EPSG desconocido: ValueError, no un traceback."""
    roto = tmp_path / "roto.geojson"
    roto.write_bytes(b"{no json")
    with pytest.raises(ValueError, match="no es un formato"):
        cabecera(roto)
    origen = tmp_path / "p.csv"
    pd.DataFrame(XY, columns=["este", "norte"]).to_csv(origen, index=False)
    with pytest.raises(ValueError, match="distintas"):
        convertir(origen, tmp_path, "gpkg", x="este", y="este", epsg=CRS)
    with pytest.raises(ValueError, match="no es un sistema de coordenadas"):
        convertir(origen, tmp_path, "gpkg", x="este", y="norte", epsg=999999)


def test_ruta_destino_agrega_sufijo(tmp_path):
    assert aviso_destino("x/capa.gpkg", tmp_path, "shp") is None
    (tmp_path / "capa.shp").touch()
    assert ruta_destino("x/capa.gpkg", tmp_path, "shp").name == "capa (1).shp"
    assert aviso_destino("x/capa.gpkg", tmp_path, "shp") == (
        "Se guardará como capa (1).shp: capa.shp ya existe en esta carpeta")
    # Un hermano suelto del shp también ocupa el nombre
    (tmp_path / "capa (1).dbf").touch()
    assert ruta_destino("x/capa.gpkg", tmp_path, "shp").name == "capa (2).shp"
    (tmp_path / "capa (2).shp.xml").touch()  # metadatos de ArcGIS
    assert ruta_destino("x/capa.gpkg", tmp_path, "shp").name == "capa (3).shp"
    (tmp_path / "capa (3).CLAVE.atx").touch()  # índice de ArcGIS de un campo
    (tmp_path / "capa (4).FIX").touch()  # geophis no distingue mayúsculas al reemplazar
    assert ruta_destino("x/capa.gpkg", tmp_path, "shp").name == "capa (5).shp"
    # Pero no ocupa el de otro formato
    assert ruta_destino("x/capa.gpkg", tmp_path, "gpkg").name == "capa.gpkg"


def test_cabecera_csv_da_columnas_sin_crs(tmp_path):
    origen = tmp_path / "p.csv"
    pd.DataFrame(XY, columns=["este", "norte"]).to_csv(origen, index=False)
    info = cabecera(origen)
    assert info["campos"] == ["este", "norte"]
    assert info["tipos"] == {"Point"} and not info["crs"]


def test_csv_de_excel_en_espanol(tmp_path):
    """Separador ";", coma decimal y cp1252, como lo guarda Excel en español."""
    origen = tmp_path / "es.csv"
    origen.write_bytes("nombre;este;norte\nPeña;500000,5;2300000\n".encode("cp1252"))
    info = cabecera(origen)
    assert info["campos"] == ["nombre", "este", "norte"]
    assert info["xy"] == ("este", "norte")
    salida = convertir(origen, tmp_path, "gpkg", x="este", y="norte", epsg=CRS)
    gdf = geo.cargar(salida)
    assert gdf["nombre"][0] == "Peña" and gdf.geometry[0].x == 500000.5


def test_cabecera_shp_y_opciones_geom(tmp_path):
    origen = tmp_path / "l.shp"
    geo.cargar(capa_prueba(tmp_path, "LineString")).to_file(origen)
    info = cabecera(origen)
    assert info["crs"] and info["tipos"] == {"LineString"}
    assert list(opciones_geom(info["tipos"]).values()) == [
        "sin_cambio", "linea_a_poligono", "vertices_a_puntos", "entidad_a_punto"]


def test_cabecera_gpkg_lista_capas(tmp_path):
    origen = tmp_path / "multi.gpkg"
    for tipo in ("Point", "Polygon"):
        geo.cargar(capa_prueba(tmp_path, tipo)).to_file(origen, layer=tipo)
    info = cabecera(origen, "Polygon")
    assert info["capas"] == ["Point", "Polygon"]
    assert info["tipos"] == {"Polygon"}


def test_validaciones(tmp_path):
    crs = {"crs": "EPSG:32613"}
    sin_crs = {"crs": None}
    assert validar(sin_crs, tmp_path, "shp") is None
    assert validar(crs, tmp_path, "shp") is None
    assert validar(None, tmp_path, "shp") == T["faltan_datos"]
    assert validar(sin_crs, tmp_path, "") == T["faltan_datos"]
    assert validar(sin_crs, tmp_path / "falta", "shp") == T["carpeta_mala"]
    tabla = {"crs": None, "xy": ("este", None)}
    assert validar(tabla, tmp_path, "shp", "este", None) == T["faltan_xy"]
    assert validar(tabla, tmp_path, "shp", "este", "b") is None


def test_epsg_utm():
    assert epsg_utm("13", "Norte", "WGS84") == 32613
    assert epsg_utm("19", "Sur", "WGS84") == 32719
    assert epsg_utm("13", "Norte", "NAD27") == 26713
    # NAD27 UTM no existe fuera del norte, zonas 1 a 22: cae en WGS84
    assert epsg_utm("23", "Norte", "NAD27") == 32623
    assert epsg_utm("13", "Sur", "NAD27") == 32713


def test_opciones_geom_hablan_de_la_entrada():
    assert list(opciones_geom({"Point"})) == [
        "Mantener puntos", "Unir en una línea", "Unir en un polígono"]
    assert opciones_geom({"Polygon"})["Contorno como línea"] == "poligono_a_linea"
    # puntos y polígonos mezclados: nada encaja con ambos, así que el menú se oculta
    assert list(opciones_geom({"Point", "Polygon"})) == ["Mantener geometría"]
    assert list(opciones_geom(None)) == ["Mantener geometría"]
    # una familia sin textos propios se lee como mixta
    assert list(opciones_geom({"GeometryCollection"})) == ["Mantener geometría"]


def test_opciones_geom_encajan_con_la_salida():
    # una tabla solo guarda atributos: unir puntos en formas no tiene sentido
    assert list(opciones_geom({"Point"}, "csv")) == ["Mantener puntos"]
    assert set(opciones_geom({"Polygon"}, "xlsx").values()) == {
        "sin_cambio", "entidad_a_punto", "vertices_a_puntos"}
    # GPX no tiene polígonos
    assert "puntos_a_poligono" not in opciones_geom({"Point"}, "gpx").values()
    assert "puntos_a_poligono" in opciones_geom({"Point"}, "kmz").values()
    # polígonos a GPX: "Mantener" mentiría, la primera opción es el contorno
    assert list(opciones_geom({"Polygon"}, "gpx")) == [
        "Contorno como línea", "Un punto por vértice", "Un punto por polígono"]


def test_cabecera_kml_lee_familias(tmp_path):
    origen = tmp_path / "p.kml"
    geo.guardar(geo.cargar(capa_prueba(tmp_path, "Point")), origen)
    assert cabecera(origen)["tipos"] == {"Point"}


def test_en_grados():
    info = {"xy": ("lon", "lat"), "columnas_lon": {"lon", "lat"}, "columnas_lat": {"lat"}}
    assert en_grados(info, "lon", "lat")
    assert not en_grados(info, "este", "norte")
    assert not en_grados(info, "lat", "lat")
    # capas: las cuatro esquinas de la extensión
    assert en_grados({"extension": (-104.5, 19.0, -103.0, 20.0)})
    assert not en_grados({"extension": (650000.0, 2100000.0, 651000.0, 2101000.0)})
    assert not en_grados({"extension": (-104.5, 19.0, -103.0, 95.0)})
    assert not en_grados({"extension": None})  # capa vacía


def test_shp_sin_prj_en_grados(tmp_path):
    """Sin .prj, la extensión dice si las coordenadas son grados."""
    origen = tmp_path / "sin_prj.shp"
    gpd.GeoDataFrame(geometry=[Point(-104.5, 19.0)], crs=4326).to_file(origen)
    origen.with_suffix(".prj").unlink()
    info = cabecera(origen)
    assert info["crs"] is None and en_grados(info)
    salida = convertir(origen, tmp_path, "kml", epsg=4326)
    assert geo.cargar(salida).geometry.iloc[0].x == pytest.approx(-104.5)


def test_aviso_tabla_cuando_se_pierde_la_forma():
    textos = ["Un punto por polígono", "Un punto por vértice"]
    aviso = aviso_tabla({"Polygon"}, "sin_cambio", "xlsx", textos)
    assert "sin la forma de los polígonos" in aviso
    assert '"Un punto por polígono" o "Un punto por vértice"' in aviso
    assert "las líneas y los polígonos" in aviso_tabla({"LineString", "Polygon"}, "sin_cambio",
                                                "csv", [])
    # los puntos conservan X/Y y las capas su forma: nada que avisar
    assert aviso_tabla({"Point"}, "sin_cambio", "csv", []) is None
    assert aviso_tabla({"Polygon"}, "entidad_a_punto", "csv", []) is None
    assert aviso_tabla({"Polygon"}, "sin_cambio", "shp", textos) is None
    assert aviso_tabla(None, "sin_cambio", "csv", []) is None  # capa vacía


def test_para_usuario_quita_pistas_de_codigo():
    """geophis: pista en línea `   Haz:` y función tras `Aviso`; al panel van sin ellas."""
    texto = "Aviso guardar: 2 columna(s) con el mismo valor\n   Haz: conservar_campos(gdf)"
    assert para_usuario(texto) == "Aviso: 2 columna(s) con el mismo valor"
    assert para_usuario("   Haz: limpiar_vacias(gdf)") == ""
    assert para_usuario("   Salen con 0 % de pendiente") == "   Salen con 0 % de pendiente"
    error = "recortar: una geometría no es válida\n   Haz: reparar_geometrias(capa) antes"
    assert para_usuario(error) == "una geometría no es válida"
    propio = "Formato de entrada no soportado: .x"  # error de nahual, sin prefijo
    assert para_usuario(propio) == propio


def test_multipuntos_a_tabla_una_fila_por_punto(tmp_path):
    """calcular_coordenadas rechaza multipuntos: se separan antes, una fila por punto."""
    origen = tmp_path / "mp.geojson"
    gpd.GeoDataFrame({"grupo": ["a"]}, geometry=[MultiPoint(XY)], crs=CRS).to_file(origen)
    tabla = pd.read_csv(convertir(origen, tmp_path, "csv"))
    assert list(tabla["X"]) == [x for x, _ in XY]
    assert list(tabla["grupo"]) == ["a"] * len(XY)


def avisos_de(fn, *args, **kwargs):
    """Corre fn y separa lo que imprime y avisa geophis como lo hace la ventana."""
    with capturar() as textos:
        fn(*args, **kwargs)
    return avisos_para_usuario(textos)


def test_avisos_que_importan_llegan(tmp_path):
    """Un caso real por fragmento de IMPORTA: si geophis cambia la frase, falla."""
    csv = tmp_path / "huecos.csv"
    csv.write_text("x,y\n500000,2300000\n,\n500100,2300100\n", encoding="utf-8")
    avisos, _ = avisos_de(convertir, csv, tmp_path, "gpkg", x="x", y="y", epsg=CRS)
    assert avisos == ["Algunas filas no tienen coordenadas y no salen en el mapa"]

    mixta = tmp_path / "mixta.geojson"
    gpd.GeoDataFrame(geometry=[Point(XY[0]), LineString(XY)], crs=CRS).to_file(mixta)
    avisos, _ = avisos_de(convertir, mixta, tmp_path, "geojson")
    assert avisos == [IMPORTA["mezcla geometrías"]]

    avisos, _ = avisos_de(convertir, capa_prueba(tmp_path, "Polygon"), tmp_path, "gpx")
    assert set(avisos) == {IMPORTA["contorno como línea"],
                           "GPX no admite todos los campos. No se guardaron: grupo"}

    largo = tmp_path / "largo.geojson"
    gpd.GeoDataFrame({"nota": ["a" * 300]}, geometry=[Point(XY[0])], crs=CRS).to_file(largo)
    avisos, _ = avisos_de(convertir, largo, tmp_path, "shp")
    assert avisos == ["Se cortaron textos muy largos en nota: en GPKG salen completos"]

    csv.write_text("x,y,geometry\n500000,2300000,a\n", encoding="utf-8")
    avisos, _ = avisos_de(convertir, csv, tmp_path, "kml", x="x", y="y", epsg=CRS)
    assert avisos == [IMPORTA["columna 'geometry' del archivo se pierde"]]

    con_z = tmp_path / "con_z.gpkg"
    gpd.GeoDataFrame({"Z": [7.0], "nota": ["a" * 40_000],
                      "f": pd.to_datetime(["2026-01-01T10:00:00Z"])},
                     geometry=[Point(500000, 2300000, 1500)], crs=CRS).to_file(con_z)
    avisos, _ = avisos_de(convertir, con_z, tmp_path, "xlsx")
    assert set(avisos) == {IMPORTA["columna 'Z' se reemplaza"],
                           IMPORTA["Excel no guarda zona horaria"],
                           IMPORTA["lo que cabe en una celda de Excel"]}

    csv.write_text('id,WKT\n1,hola\n2,"POINT (500000 2300000)"\n', encoding="utf-8")
    avisos, _ = avisos_de(convertir, csv, tmp_path, "gpkg", epsg=CRS)
    assert avisos == [IMPORTA["WKT que no se puede leer"]]

    vacia = tmp_path / "vacia.geojson"
    vacia.write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")
    for tipo in ("shp", "csv"):
        assert avisos_de(convertir, vacia, tmp_path, tipo)[0] == [IMPORTA["no tiene entidades"]]
    csv.write_text("x,y\n", encoding="utf-8")
    avisos, _ = avisos_de(convertir, csv, tmp_path, "gpkg", x="x", y="y", epsg=CRS)
    assert avisos == [IMPORTA["no tiene filas"]]

    csv.write_text("grupo,x,y\na,500000,2300000\na,500100,2300000\n,500200,2300100\n",
                   encoding="utf-8")
    avisos, _ = avisos_de(convertir, csv, tmp_path, "gpkg", "puntos_a_linea", x="x", y="y",
                          epsg=CRS, campo="grupo")
    assert avisos == [IMPORTA["no entran en ningún grupo"]]

    con_y_sin_z = tmp_path / "z.geojson"
    gpd.GeoDataFrame(geometry=[Point(*XY[0], 1500), Point(XY[1])], crs=CRS).to_file(con_y_sin_z)
    avisos, _ = avisos_de(convertir, con_y_sin_z, tmp_path, "gpkg", "puntos_a_linea")
    assert avisos == [IMPORTA["vienen sin elevación"]]

    csv.write_text("x,y\n-104,20\n600000,2200000\n", encoding="utf-8")
    avisos, _ = avisos_de(convertir, csv, tmp_path, "gpkg", x="x", y="y", epsg=4326)
    assert avisos == [IMPORTA["estar en grados y"]]


def test_avisos_nombran_los_campos(tmp_path):
    """Hasta 5 campos en la ventana y todos en el log, con el texto real de geophis."""
    origen = tmp_path / "campos.geojson"
    campos = ["predio", "uso, actual", "l'eau", "c4", "c5", "c6", "c7"]
    gpd.GeoDataFrame({c: ["ñ" * 200] for c in campos}, geometry=[Point(XY[0])],
                     crs=CRS).to_file(origen)
    lista = "predio, uso, actual, l'eau, c4, c5 y 2 más"
    avisos, resto = avisos_de(convertir, origen, tmp_path, "gpx")
    assert avisos == [f"GPX no admite todos los campos. No se guardaron: {lista}"]
    assert any("c7" in r for r in resto)
    avisos, resto = avisos_de(convertir, origen, tmp_path, "shp")
    assert avisos == [f"Se cortaron textos muy largos en {lista}: en GPKG salen completos"]
    assert any("c7" in r for r in resto)

    # dos archivos de una misma conversión: un solo aviso, sin repetir campos
    aviso = "Aviso guardar: GPX solo guarda name; se descartan {}."
    avisos, _ = avisos_para_usuario([aviso.format(["a"]) + "\n" + aviso.format(["a", "b"])])
    assert avisos == ["GPX no admite todos los campos. No se guardaron: a, b"]
    # si geophis cambia la lista queda el aviso general
    assert avisos_para_usuario(["Aviso guardar: GPX solo guarda name"])[0] == [
        IMPORTA["GPX solo guarda"]]


def test_ruido_va_al_log(tmp_path):
    """Nombres largos a SHP y datum NAD27: nada a la ventana."""
    largos = tmp_path / "largos.geojson"
    gpd.GeoDataFrame({"nombre_muy_largo": ["x", "y"]},
                     geometry=[Point(p) for p in XY[:2]], crs=CRS).to_file(largos)
    avisos, resto = avisos_de(convertir, largos, tmp_path, "shp")
    assert avisos == [] and resto  # geophis sí avisa, pero al log
    nad27 = tmp_path / "nad27.geojson"
    gpd.GeoDataFrame(geometry=[Point(650000, 2100000)], crs=26713).to_file(nad27)
    avisos, resto = avisos_de(convertir, nad27, tmp_path, "kml")
    assert avisos == [] and any("datum" in r for r in resto)


def test_nunca_pisa_lo_que_geophis_reemplaza():
    """Si geophis añade una extensión a su juego de shp, aquí falla."""
    juego = {e.lstrip(".") for e in geo._rutas._JUEGO[".shp"]}
    assert juego - {"atx"} <= set(HERMANOS_SHP)  # .atx va aparte, por campo


@pytest.mark.parametrize("geom", ["puntos_a_linea", "puntos_a_poligono"])
def test_agrupar_por_un_campo_vacio_falla_sin_escribir(tmp_path, geom):
    csv = tmp_path / "sin_grupo.csv"
    csv.write_text("grupo,x,y\n" + "".join(f",{x},{y}\n" for x, y in XY), encoding="utf-8")
    with pytest.raises(ValueError, match="ningún punto tiene valor en el campo 'grupo'"):
        convertir(csv, tmp_path, "gpkg", geom, x="x", y="y", epsg=CRS, campo="grupo")
    assert list(tmp_path.iterdir()) == [csv]


def test_waypoints_de_gpx_a_linea_conservan_la_elevacion(tmp_path):
    origen = tmp_path / "w.gpx"
    origen.write_text(
        '<gpx version="1.1" creator="x" xmlns="http://www.topografix.com/GPX/1/1">'
        '<wpt lat="20" lon="-104"><ele>1500</ele></wpt>'
        '<wpt lat="21" lon="-104"><ele>1510</ele></wpt></gpx>', encoding="utf-8")
    salida = convertir(origen, tmp_path, "gpkg", "puntos_a_linea")
    assert list(geo.cargar(salida).geometry.iloc[0].coords) == [(-104, 20, 1500), (-104, 21, 1510)]
