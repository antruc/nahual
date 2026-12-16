"""Conversión de todas las capas: un archivo por tipo de geometría."""

import geopandas as gpd
import geophis as geo
import pytest
from shapely.geometry import GeometryCollection, LineString, Point, Polygon

from nahual.app import (
    IMPORTA,
    avisos_para_usuario,
    cabecera,
    capturar,
    convertir,
    convertir_todo,
    ofrece_todo,
    para_usuario,
    ruta_destino,
)

GPX = """<gpx version="1.1" creator="GaiaGPS" xmlns="http://www.topografix.com/GPX/1/1">
<wpt lat="20" lon="-105"><name>w</name></wpt>
<rte><name>r</name><rtept lat="20" lon="-105"/><rtept lat="21" lon="-105"/></rte>
<trk><name>t</name><trkseg><trkpt lat="20" lon="-105"/><trkpt lat="21" lon="-105"/></trkseg>
<trkseg><trkpt lat="20" lon="-105"/></trkseg></trk></gpx>"""


@pytest.fixture
def gaia(tmp_path):
    ruta = tmp_path / "gaia.gpx"
    ruta.write_text(GPX, encoding="utf-8")
    return ruta


def test_gpx_mixto_a_shp(tmp_path, gaia):
    info = cabecera(gaia)
    assert info["capas"] == ["waypoints", "routes", "tracks"]
    assert ofrece_todo(info, "shp") and not ofrece_todo(info, "csv")
    with capturar() as textos:
        rutas = convertir_todo(gaia, tmp_path, "shp")
    assert [r.name for r in rutas] == ["gaia_puntos.shp", "gaia_lineas.shp"]
    assert [len(geo.cargar(r)) for r in rutas] == [1, 2]
    assert avisos_para_usuario(textos)[0] == ["Se omitieron líneas con menos de dos puntos"]


def test_todo_nunca_sobrescribe(tmp_path, gaia):
    (tmp_path / "gaia_lineas.dbf").touch()  # basta un hermano de un solo tipo
    assert ruta_destino(gaia, tmp_path, "shp").name == "gaia.shp"
    rutas = convertir_todo(gaia, tmp_path, "shp")
    assert [r.name for r in rutas] == ["gaia (1)_puntos.shp", "gaia (1)_lineas.shp"]
    assert (tmp_path / "gaia_lineas.dbf").stat().st_size == 0


def test_todo_a_gpx_es_un_solo_archivo(tmp_path, gaia):
    (ruta,) = convertir_todo(gaia, tmp_path, "gpx")
    assert ruta.name == "gaia (1).gpx" and ruta.read_bytes() == gaia.read_bytes()


@pytest.mark.parametrize("tipo", ["kml", "shp"])
def test_aviso_de_formas_defectuosas_de_origen(tmp_path, tipo):
    origen = tmp_path / "mono.geojson"
    mono = Polygon([(-105, 20), (-104, 21), (-104, 20), (-105, 21)])
    gpd.GeoDataFrame(geometry=[mono], crs=4326).to_file(origen)
    with capturar() as textos:
        convertir_todo(origen, tmp_path, tipo)
    assert IMPORTA["defectuosas de origen"] in avisos_para_usuario(textos)[0]


@pytest.mark.parametrize("error", [OSError("disco lleno"), RuntimeError("raro")])
def test_fallo_a_la_mitad_dice_que_hay_archivos_escritos(tmp_path, gaia, monkeypatch, error):
    guardar = geo.archivo.guardar

    def falla(gdf, ruta, **kw):
        if "_lineas" in str(ruta):
            raise error
        return guardar(gdf, ruta, **kw)

    monkeypatch.setattr(geo.archivo, "guardar", falla)
    with capturar() as textos, pytest.raises(type(error)) as e:
        convertir_todo(gaia, tmp_path, "shp")
    # OSError llega a la ventana con las rutas; otro error sale ahí como inesperado
    en_error = "gaia_puntos.shp" in para_usuario(str(e.value))
    en_aviso = IMPORTA["ya quedaron escritos"] in avisos_para_usuario(textos)[0]
    assert en_error or en_aviso


def test_una_capa_de_gpx_a_gpx_conserva_la_hora(tmp_path):
    punto = '<trkpt lat="2{}" lon="-105"><time>2026-01-01T10:0{}:00Z</time></trkpt>'
    origen = tmp_path / "con_hora.gpx"
    origen.write_text(GPX.replace(
        "<trkseg>", "<trkseg>" + punto.format(0, 0) + punto.format(1, 1), 1), encoding="utf-8")
    salida = convertir(origen, tmp_path, "gpx", capa="tracks")
    texto = salida.read_text(encoding="utf-8")
    assert texto.count("<time>") == 2 and "<wpt" not in texto


def test_coleccion_a_shp_ofrece_todo(tmp_path):
    origen = tmp_path / "gc.geojson"
    gc = GeometryCollection([Point(0, 0), LineString([(0, 0), (1, 1)])])
    gpd.GeoDataFrame(geometry=[gc], crs=4326).to_file(origen)
    info = cabecera(origen)
    assert ofrece_todo(info, "shp") and not ofrece_todo(info, "gpkg")
    rutas = convertir_todo(origen, tmp_path, "shp")
    assert [r.name for r in rutas] == ["gc_puntos.shp", "gc_lineas.shp"]
