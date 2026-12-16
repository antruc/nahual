"""Pruebas de humo de la ventana: los slots que llenan los menús y el aviso al cerrar.

No corre ningún bucle de eventos, así que las llamadas a la interfaz que encola
el hilo de arranque nunca llegan: cada prueba mueve los slots a mano.
"""

import os

import geopandas as gpd
import geophis as geo
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAccessible, QCloseEvent
from PySide6.QtWidgets import QApplication, QMessageBox
from shapely.geometry import GeometryCollection, LineString, Point

from nahual.app import Nahual, T, ajustes, cabecera, cargar_geophis, partible

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    # Antes de la primera ventana: su hilo importa geophis a la vez que la prueba
    # importa pyogrio, y los dos imports se bloquean entre sí
    cargar_geophis()
    return QApplication.instance() or QApplication([])


@pytest.fixture
def abrir(app, tmp_path_factory):
    """Abre ventanas nuevas y las cierra al final de la prueba.

    Cada prueba guarda sus opciones en su propia carpeta, no en el INI del
    usuario: ninguna hereda lo que dejó otra.
    """
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope,
                      str(tmp_path_factory.mktemp("ajustes")))
    abiertas = []

    def nueva():
        abiertas.append(Nahual())
        return abiertas[-1]

    yield nueva
    for win in abiertas:
        win.ocupado = False
        win.close()


@pytest.fixture
def ventana(abrir):
    return abrir()


def test_mostrar_cabecera_geometry_collection(tmp_path, ventana):
    origen = tmp_path / "gc.geojson"
    gc = GeometryCollection([Point(0, 0), LineString([(0, 0), (1, 1)])])
    gpd.GeoDataFrame(geometry=[gc], crs=4326).to_file(origen)
    info = cabecera(origen)
    ventana.ruta_entrada = origen
    ventana.mostrar_cabecera(info)
    assert ventana.mapa_geom == {"Mantener geometría": "sin_cambio"}


def test_aviso_de_tabla_sale_al_elegir(tmp_path, ventana):
    origen = tmp_path / "pol.geojson"
    gpd.GeoDataFrame(geometry=[Point(0, 0).buffer(1)], crs=4326).to_file(origen)
    ventana.ruta_entrada = origen
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("csv")
    assert not ventana.etiqueta_aviso.isHidden()
    assert "los polígonos" in ventana.etiqueta_aviso.text()
    ventana.sel_geom.setCurrentText("Un punto por polígono")
    assert ventana.etiqueta_aviso.isHidden()
    ventana.sel_geom.setCurrentText("Mantener polígonos")
    ventana.sel_tipo.setCurrentText("gpx")
    assert ventana.sel_geom.currentText() == "Contorno como línea"


def test_ordenar_por_solo_cuando_importa_el_orden(tmp_path, ventana):
    origen = tmp_path / "pts.geojson"
    gpd.GeoDataFrame({"num": [1, 2, 3]}, geometry=[Point(0, 0), Point(1, 0), Point(1, 1)],
                     crs=4326).to_file(origen)
    ventana.ruta_entrada = origen
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("gpkg")
    assert ventana.caja_orden.isHidden()  # mantener puntos
    ventana.sel_geom.setCurrentText("Unir en una línea")
    assert not ventana.caja_orden.isHidden()
    ventana.sel_geom.setCurrentText("Unir en un polígono")
    assert not ventana.caja_orden.isHidden()  # forma "Por orden"
    ventana.sel_forma.setCurrentText("Convexa")
    assert ventana.caja_orden.isHidden()


@pytest.mark.parametrize(("estado", "respuesta", "cierra"), [
    (T["convirtiendo"], QMessageBox.No, False),
    (T["convirtiendo"], QMessageBox.Yes, True),
    (T["leyendo"], QMessageBox.No, True),  # leer no escribe nada: no pregunta
])
def test_cerrar_pregunta_solo_a_media_conversion(ventana, monkeypatch, estado, respuesta, cierra):
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: respuesta)
    ventana.ocupado, ventana.estado = True, estado
    evento = QCloseEvent()
    ventana.closeEvent(evento)
    assert evento.isAccepted() == cierra


def test_recuerda_las_opciones_de_la_ultima_conversion(tmp_path, abrir):
    ventana = abrir()
    origen = tmp_path / "pts.geojson"
    gpd.GeoDataFrame(geometry=[Point(0, 0), Point(1, 0), Point(1, 1)],
                     crs=4326).to_file(origen)
    ventana.ruta_entrada, ventana.ruta_carpeta = origen, tmp_path
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("kml")
    ventana.sel_geom.setCurrentText("Unir en un polígono")
    ventana.sel_forma.setCurrentText("Convexa")
    ventana.ultimo_destino = tmp_path / "pts.kml"
    ventana.terminar("Listo: pts.kml")
    assert ajustes().value("carpeta_salida") == str(tmp_path)

    nueva = abrir()
    assert nueva.sel_tipo.currentText() == "kml"
    assert nueva.sel_forma.currentText() == "Convexa"
    nueva.ruta_entrada = origen
    nueva.mostrar_cabecera(cabecera(origen))
    assert nueva.clave_geom() == "puntos_a_poligono"
    # una geometría guardada que no encaja cae en la primera opción
    nueva.geom_elegida = "linea_a_poligono"
    nueva.mostrar_cabecera(cabecera(origen))
    assert nueva.clave_geom() == "sin_cambio"
    # un valor guardado que ya no existe no elige nada
    ajustes().setValue("tipo", "dxf")
    assert abrir().sel_tipo.currentText() == ""


def test_convertir_capa_con_campos(tmp_path, ventana, monkeypatch):
    # X/Y ocultos no deben llegar a geophis: leería la capa como tabla
    origen = tmp_path / "pts.geojson"
    gpd.GeoDataFrame({"nombre": ["a", "b"]}, geometry=[Point(0, 0), Point(1, 1)],
                     crs=4326).to_file(origen)
    ventana.ruta_entrada, ventana.ruta_carpeta = origen, tmp_path
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("kml")
    ventana.sel_geom.setCurrentText("Mantener puntos")
    tarea = {}
    monkeypatch.setattr(ventana, "iniciar", lambda _, fn, *args: tarea.update(fn=fn, args=args))
    ventana.ocupado = False
    ventana.al_convertir()
    assert tarea["fn"](*tarea["args"]) == "Listo: pts.kml"


def test_franja_con_aviso_solo_con_avisos(ventana):
    ventana.terminar("Listo: a.shp")
    assert ventana.icono_estado.text() == "✓"
    assert ventana.etiqueta_estado.text() == "Listo: a.shp"
    ventana.terminar("Listo: a.gpx", ["GPX no admite polígonos: se guardó su contorno como línea"])
    assert ventana.icono_estado.text() == "!"
    assert ventana.etiqueta_estado.text().endswith("contorno como línea")
    assert ventana.estado == "Listo: a.gpx"  # solo el mensaje, sin los avisos


def test_zona_utm_solo_sin_crs_en_metros(tmp_path, ventana):
    csv = tmp_path / "utm.csv"
    csv.write_text("este,norte\n650000,2100000\n650100,2100100\n", encoding="utf-8")
    ventana.ruta_entrada = csv
    ventana.mostrar_cabecera(cabecera(csv))
    ventana.sel_tipo.setCurrentText("kml")
    assert not ventana.caja_zona.isHidden()
    ventana.sel_zona.setCurrentText("13")
    ventana.sel_hemisferio.setCurrentText("Norte")
    ventana.sel_datum.setCurrentText("NAD27")
    assert not ventana.sel_datum.isHidden() and ventana.epsg_entrada() == 26713
    ventana.sel_hemisferio.setCurrentText("Sur")  # NAD27 no existe en el sur
    assert ventana.sel_datum.isHidden() and ventana.epsg_entrada() == 32713

    grados = tmp_path / "grados.csv"
    grados.write_text("lon,lat\n-104.5,19.0\n-104.4,19.1\n", encoding="utf-8")
    ventana.ruta_entrada = grados
    ventana.mostrar_cabecera(cabecera(grados))
    assert ventana.caja_zona.isHidden() and ventana.epsg_entrada() == 4326


def test_xy_sin_reconocer_quedan_vacias_y_se_piden(tmp_path, ventana, monkeypatch):
    """Con `id` elegida por omisión los puntos salían en otro lugar, sin aviso."""
    csv = tmp_path / "t.csv"
    csv.write_text("id,este,b\n7,500000,2270000\n", encoding="utf-8")
    ventana.ruta_entrada, ventana.ruta_carpeta = csv, tmp_path
    ventana.mostrar_cabecera(cabecera(csv))
    ventana.sel_tipo.setCurrentText("gpkg")
    assert (ventana.sel_x.currentText(), ventana.sel_y.currentText()) == ("este", "")
    tarea = {}
    monkeypatch.setattr(ventana, "iniciar", lambda _, fn, *args: tarea.update(fn=fn, args=args))
    ventana.ocupado = False
    ventana.al_convertir()
    assert ventana.estado == T["faltan_xy"] and not tarea
    ventana.sel_y.setCurrentText("b")
    ventana.al_convertir()
    assert tarea["fn"](*tarea["args"]) == "Listo: t.gpkg"


def test_csv_con_wkt_en_grados_no_pide_xy_ni_zona(tmp_path, ventana):
    """Es una capa: con la zona UTM saldría en otro lugar, sin aviso."""
    csv = tmp_path / "w.csv"
    csv.write_text('id,WKT\n1,"POLYGON ((-104 20,-103 20,-103 21,-104 20))"\n', encoding="utf-8")
    ventana.ruta_entrada = csv
    ventana.mostrar_cabecera(cabecera(csv))
    ventana.sel_tipo.setCurrentText("kml")
    assert ventana.caja_x.isHidden() and ventana.caja_zona.isHidden()
    assert ventana.epsg_entrada() == 4326 and "Mantener polígonos" in ventana.mapa_geom


def test_sin_memoria_llega_el_mensaje_de_geophis(ventana, monkeypatch):
    dicho = []
    monkeypatch.setattr(ventana, "ui", lambda fn, *args: dicho.append(args[0]))

    def agotada():
        raise MemoryError("convertir: no hay memoria suficiente")

    ventana.trabajar(agotada)
    assert dicho == ["Error: no hay memoria suficiente"]


def test_ruta_larga_baja_de_linea_y_la_ventana_crece(tmp_path, ventana):
    assert partible("C:/a/b.shp") == "C:/\u200ba/\u200bb.shp"
    alto = ventana.height()
    ventana.etiqueta_carpeta.setText(partible(tmp_path / ("carpeta larga " * 30)))
    ventana.crecer()
    assert ventana.height() > alto


def test_al_cargar_geophis_la_ventana_encoge(ventana):
    ventana.progreso.setVisible(True)
    ventana.poner_estado(T["cargando"])
    alto = ventana.height()
    ventana.terminar("")
    # justo, no solo menos: el mínimo viejo de la ventana o un alto de -1 lo frenaban
    assert 0 < ventana.height() == ventana.alto_justo() < alto


GPX = """<gpx version="1.1" creator="GaiaGPS" xmlns="http://www.topografix.com/GPX/1/1">
<wpt lat="20" lon="-105"/><wpt lat="21" lon="-105"/>
<trk><trkseg><trkpt lat="20" lon="-105"/><trkpt lat="21" lon="-105"/></trkseg></trk></gpx>"""


def test_todo_por_defecto_en_gpx_mixto(tmp_path, ventana, monkeypatch):
    origen = tmp_path / "gaia.gpx"
    origen.write_text(GPX, encoding="utf-8")
    (tmp_path / "gaia_lineas.dbf").touch()
    ventana.ruta_entrada, ventana.ruta_carpeta = origen, tmp_path
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("shp")
    assert ventana.es_todo() and not ventana.caja_capa.isHidden()
    assert ventana.sel_capa.currentText() == T["todo"] and ventana.caja_geom.isHidden()
    assert ventana.etiqueta_destino.text().endswith("gaia (1)")  # ocupado solo el de líneas

    tarea = {}
    monkeypatch.setattr(ventana, "iniciar", lambda _, fn, *args: tarea.update(fn=fn, args=args))
    ventana.ocupado = False
    ventana.al_convertir()
    assert tarea["fn"](*tarea["args"]) == (
        "Listo: gaia (1)_puntos.shp (2 elementos), gaia (1)_lineas.shp (1 elemento)")

    # una tabla no admite "Todo": avisa de lo que queda fuera
    ventana.sel_tipo.setCurrentText("csv")
    assert not ventana.es_todo() and "waypoints, el archivo trae 1 más" in (
        ventana.etiqueta_aviso.text())
    # la capa que elige el usuario se conserva al cambiar de formato
    ventana.sel_tipo.setCurrentText("kml")
    assert ventana.es_todo()
    ventana.sel_capa.setCurrentText("waypoints")
    ventana.sel_tipo.setCurrentText("shp")
    assert not ventana.es_todo() and not ventana.caja_geom.isHidden()


def test_todo_en_una_capa_mixta_deja_cambiar_la_geometria(tmp_path, ventana):
    origen = tmp_path / "mixta.geojson"
    gpd.GeoDataFrame(geometry=[LineString([(0, 0), (1, 1)]), Point(0, 0).buffer(1)],
                     crs=4326).to_file(origen)
    ventana.ruta_entrada = origen
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("shp")
    assert ventana.es_todo()
    ventana.sel_capa.setCurrentIndex(1)
    ventana.sel_geom.setCurrentText("Un punto por entidad")
    assert ventana.clave_geom() == "entidad_a_punto" and not ventana.caja_geom.isHidden()
    ventana.sel_tipo.setCurrentText("gpkg")  # gpkg sí mezcla tipos: no hace falta
    assert not ventana.hay_todo and ventana.caja_capa.isHidden()


def test_gpkg_de_varias_capas_empieza_en_la_primera(tmp_path, ventana):
    origen = tmp_path / "dos.gpkg"
    for capa in ("pozos", "casas"):
        gpd.GeoDataFrame(geometry=[Point(0, 0)], crs=4326).to_file(origen, layer=capa)
    ventana.ruta_entrada = origen
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("shp")
    assert ventana.hay_todo and ventana.sel_capa.currentText() == "pozos"


def test_el_contorno_que_impone_gpx_no_se_queda(tmp_path, abrir):
    origen = tmp_path / "pol.geojson"
    gpd.GeoDataFrame(geometry=[Point(0, 0).buffer(1)], crs=4326).to_file(origen)
    ventana = abrir()
    ventana.ruta_entrada, ventana.ruta_carpeta = origen, tmp_path
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("gpx")
    assert ventana.clave_geom() == "poligono_a_linea"
    ventana.guardar_opciones()
    for win in (ventana, abrir()):  # ni al cambiar de formato ni en la próxima sesión
        win.ruta_entrada = origen
        win.mostrar_cabecera(cabecera(origen))
        win.sel_tipo.setCurrentText("shp")
        assert win.clave_geom() == "sin_cambio"
    # la que elige el usuario sí se conserva, aunque un formato no la admita
    ventana.sel_geom.setCurrentText("Un punto por vértice")
    ventana.sel_tipo.setCurrentText("gpx")
    assert ventana.clave_geom() == "vertices_a_puntos"


def test_nombres_del_archivo_no_se_leen_como_html(ventana):
    for etiqueta in (ventana.etiqueta_entrada, ventana.etiqueta_carpeta, ventana.etiqueta_estado,
                     ventana.etiqueta_aviso, ventana.etiqueta_destino):
        assert etiqueta.textFormat() == Qt.PlainText


def test_cada_control_tiene_nombre_accesible(ventana):
    for control in ventana.controles:
        assert QAccessible.queryAccessibleInterface(control).text(QAccessible.Name)


@pytest.mark.filterwarnings("ignore:'crs' was not provided")
@pytest.mark.parametrize(("punto", "epsg"), [((400000, 2200000), 32614), ((-104, 20), 4326)])
def test_todo_mira_el_crs_de_todas_las_capas(tmp_path, ventana, punto, epsg):
    """La capa activa trae CRS y otra no: sin pedir la zona, la conversión falla."""
    origen = tmp_path / "mixto.gpkg"
    gpd.GeoDataFrame(geometry=[Point(600000, 2200000)], crs=32613).to_file(origen, layer="con")
    gpd.GeoDataFrame(geometry=[Point(punto)]).to_file(origen, layer="sin")
    ventana.ruta_entrada = origen
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("gpkg")
    ventana.sel_zona.setCurrentText("14")
    assert ventana.sel_capa.currentText() == "con" and ventana.epsg_entrada() is None
    assert ventana.caja_zona.isHidden()
    ventana.sel_capa.setCurrentText(T["todo"])
    assert ventana.epsg_entrada() == epsg
    assert ventana.caja_zona.isHidden() == (epsg == 4326)


@pytest.mark.parametrize("geom", ["Unir en una línea", "Unir en un polígono"])
def test_waypoints_de_gpx_se_agrupan_y_ordenan_desde_el_menu(tmp_path, ventana, monkeypatch, geom):
    """El menú ofrecía `name` y `ele`, que al convertir se llaman NAME y ELEVATION."""
    puntos = [("a", 3, 0, 1), ("b", 1, 1, 0), ("a", 1, 0, 0), ("b", 2, 2, 0), ("a", 2, 1, 1),
              ("b", 3, 2, 1)]
    origen = tmp_path / "w.gpx"
    origen.write_text(
        '<gpx version="1.1" creator="x" xmlns="http://www.topografix.com/GPX/1/1">' + "".join(
            f'<wpt lat="{y}" lon="{x}"><ele>{z}</ele><name>{n}</name></wpt>'
            for n, z, x, y in puntos) + "</gpx>", encoding="utf-8")
    ventana.ruta_entrada, ventana.ruta_carpeta = origen, tmp_path
    ventana.mostrar_cabecera(cabecera(origen))
    ventana.sel_tipo.setCurrentText("gpkg")
    ventana.sel_geom.setCurrentText(geom)
    ventana.sel_forma.setCurrentText("Por orden")
    ventana.sel_campo.setCurrentText("NAME")
    ventana.sel_orden.setCurrentText("ELEVATION")
    tarea = {}
    monkeypatch.setattr(ventana, "iniciar", lambda _, fn, *args: tarea.update(fn=fn, args=args))
    ventana.ocupado = False
    ventana.al_convertir()
    assert tarea["fn"](*tarea["args"]) == "Listo: w.gpkg"
    capa = geo.cargar(ventana.ultimo_destino)
    assert sorted(capa["NAME"]) == ["a", "b"]
    for forma in capa.geometry:
        vertices = forma.coords if geom == "Unir en una línea" else forma.exterior.coords[:-1]
        assert [z for _, _, z in vertices] == [1, 2, 3]
