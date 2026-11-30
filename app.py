"""Consulta RTEM. Ejecutar con: streamlit run app.py."""
from datetime import datetime
from hashlib import sha256
from html import escape
from io import StringIO
from pathlib import Path
import logging
import os
import re
import unicodedata
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import pandas as pd
import plotly.express as px
import streamlit as st
from diseno import encabezado_rtem, panel, generar_pdf as pdf_profesional
from mapas import mapa_para_pdf
from exportacion import explicar_error_mapa, exportar, solicitar_mapa

BASE = Path(__file__).resolve().parent
VACIO = "Sin información"
SHEET_ID = os.getenv("RTEM_SHEET_ID", "1PjTQCns0CYSzo2l1U9GXnSPS7qBAcVts-G0BwRxjSlQ")
HOJA = os.getenv("RTEM_HOJA", "Reparaciones activas")
DRIVE = os.getenv("RTEM_DRIVE_URL", "https://drive.google.com/drive/folders/1zGSlDQu5o9waFqm211P344MAqxCC8AAK")
COLORES = {"RTEM DEFINITIVA": "#28a745", "RTEM NO EJECUTADA": "#dc3545",
           "RTEM EJECUTADA PARCIAL": "#d35400", "RTEM EJECUTADA": "#ff8c00",
           "RTEM PENDIENTE REVISION": "#f1c40f"}
LOG = logging.getLogger(__name__)


def normalizar(valor):
    texto = unicodedata.normalize("NFKD", str(valor))
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).lower().split())


def columna(df, *nombres):
    """Prioriza coincidencias exactas; nunca confunde LAT con otra palabra."""
    for nombre in nombres:
        for c in df.columns:
            if normalizar(c) == normalizar(nombre):
                return c
    return None


def coordenadas(valor):
    """Lee un par decimal, con coma o punto decimal y grados opcionales."""
    texto = str(valor).strip().rstrip(".").strip("()[]").strip()
    texto = re.sub(r"([+-])[ \t]+(?=\d)", r"\1", texto)
    numero = r"[+-]?\d+(?:[.,]\d+)?"
    par = rf"({numero})[ \t]*°?(?:\s*[,;]\s*|\s+)({numero})\s*°?"
    match = re.fullmatch(par, texto)
    if not match:
        return None
    lat, lon = (float(n.replace(",", ".")) for n in match.groups())
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def preparar_csv(texto):
    if texto.lstrip().lower().startswith(("<!doctype html", "<html")):
        raise ValueError("Google devolvió una página HTML en lugar de un CSV.")
    df = pd.read_csv(StringIO(texto), dtype=str, keep_default_na=False)
    df.columns = [" ".join(str(c).split()) for c in df.columns]
    if df.columns.duplicated().any():
        raise ValueError("Hay encabezados duplicados después de normalizar espacios.")
    df = df.loc[:, [c for c in df.columns if not normalizar(c).startswith("unnamed")]]
    for c in df.columns:
        df[c] = df[c].str.strip().replace("", VACIO)
        if normalizar(c) in {"orden", "aviso", "numero de orden", "numero de aviso"}:
            df[c] = df[c].str.replace(r"^(\d+)\.0$", r"\1", regex=True)
    if not any(columna(df, n) for n in ("orden", "aviso", "estatus", "status", "área")):
        raise ValueError("El CSV no contiene columnas RTEM reconocibles. Revisa los encabezados.")
    return df


@st.cache_data(ttl=300, max_entries=4, show_spinner=False)
def cargar(sheet_id, hoja):
    url = f"https://docs.google.com/spreadsheets/d/{quote(sheet_id, safe='')}/gviz/tq?" + urlencode({"tqx": "out:csv", "sheet": hoja})
    with urlopen(Request(url, headers={"User-Agent": "RTEM/2.0"}), timeout=25) as respuesta:
        texto = respuesta.read().decode("utf-8-sig")
    return preparar_csv(texto), datetime.now().astimezone().isoformat(timespec="seconds")


def recurso(*nombres):
    return next((BASE / n for n in nombres if (BASE / n).is_file()), None)


def generar_pdf(registro, claves, actualizado, mapa=None):
    return pdf_profesional(registro, claves, actualizado, COLORES, normalizar, BASE, mapa=mapa)


def identidad_registro(registro):
    return sha256((str(registro.name) + registro.to_json()).encode()).hexdigest()[:16]


def columna_georreferencia(df):
    return columna(df, "georreferencia", "georreferenciación", "coordenadas",
                   "georreferenciación (lat, long)")


def ubicacion_registro(registro, claves):
    if claves["lat"] and claves["lon"]:
        ubicacion = coordenadas(f"{registro[claves['lat']]};{registro[claves['lon']]}")
        if ubicacion is not None:
            return ubicacion
    return coordenadas(registro[claves["geo"]]) if claves["geo"] else None


def mapa_automatico(ubicacion, clave):
    """Recupera el mapa una vez por ubicación y sesión, con reintento explícito."""
    mapas = st.session_state.setdefault("mapas_automaticos_rtem", {})
    if ubicacion not in mapas:
        with st.spinner("Cargando imagen de Google Maps…"):
            try:
                mapas[ubicacion] = (solicitar_mapa(ubicacion, clave), None)
            except (OSError, ValueError) as exc:
                mapas[ubicacion] = (None, explicar_error_mapa(exc))
    mapa, aviso = mapas[ubicacion]
    if aviso:
        st.warning(aviso)
        if st.button("Reintentar mapa automático"):
            del mapas[ubicacion]
            st.rerun()
    return mapa


def mapa_de_ficha(ubicacion, identidad):
    mapa, mapa_valido = mapa_para_pdf(ubicacion, identidad)
    clave = os.getenv("RTEM_GOOGLE_MAPS_API_KEY", "").strip()
    if mapa_valido and mapa is None and ubicacion is not None and clave:
        mapa = mapa_automatico(ubicacion, clave)
        if mapa is not None:
            st.image(mapa, caption="Google Maps · Esta imagen se incluirá en el PDF", use_container_width=True)
    if mapa is not None:
        capturas = st.session_state.setdefault("capturas_masivas_rtem", {})
        if capturas.get(identidad) != mapa:
            capturas[identidad] = mapa
            st.session_state.pop("exportacion_rtem", None)
    return mapa, mapa_valido


def exportacion_masiva(df, vista, claves, actualizado):
    st.subheader("Exportar informes")
    alcance = st.radio("Reparaciones", ["Resultados filtrados", "Todas las reparaciones"], horizontal=True)
    formato = st.radio("Formato", ["PDF consolidado", "ZIP de fichas"], horizontal=True)
    datos = vista if alcance == "Resultados filtrados" else df
    clave = os.getenv("RTEM_GOOGLE_MAPS_API_KEY", "").strip()
    automatico = st.checkbox("Generar los mapas faltantes con Google Maps", value=bool(clave), disabled=not clave)
    if not clave:
        st.caption("Configura RTEM_GOOGLE_MAPS_API_KEY en los secretos de Streamlit para generar mapas automáticamente. Se pueden reutilizar las capturas de esta sesión.")
    if automatico:
        st.caption(f"Esta exportación puede hacer hasta {len(datos)} solicitudes a Google Maps. Cada solicitud cuenta para el cupo mensual.")
    huella = (alcance, formato, automatico, actualizado, sha256(datos.to_json(orient="split").encode()).hexdigest())
    if st.button("Preparar informes", type="primary", disabled=datos.empty):
        st.session_state.pop("exportacion_rtem", None)
        capturas = st.session_state.get("capturas_masivas_rtem", {})
        registros = [(fila, ubicacion_registro(fila, claves), capturas.get(identidad_registro(fila)))
                     for _, fila in datos.iterrows()]
        barra = st.progress(0, text="Preparando informes…")
        try:
            contenido, conteo, aviso_google = exportar(
                registros, claves, actualizado, formato, generar_pdf,
                lambda numero: barra.progress(numero / len(registros), text=f"Fichas preparadas: {numero} de {len(registros)}"),
                clave=clave if automatico else "",
            )
        except Exception:
            LOG.exception("Error al preparar la exportación de RTEM")
            st.error("No se pudo preparar la exportación.")
        else:
            st.session_state["exportacion_rtem"] = (huella, contenido, conteo, aviso_google)
        finally:
            barra.empty()
    preparado = st.session_state.get("exportacion_rtem")
    if preparado and preparado[0] == huella:
        _, contenido, conteo, aviso_google = preparado
        if aviso_google:
            st.warning(aviso_google)
        st.caption(f'Fichas con mapa: {conteo["con_mapa"]} · Sin mapa: {conteo["sin_mapa"]}')
        if conteo["sin_coordenadas"]:
            st.caption(f'Fichas sin mapa por coordenadas ausentes o sin un punto único: {conteo["sin_coordenadas"]}.')
        if formato == "ZIP de fichas":
            st.download_button("Descargar ZIP", contenido, "RTEM_fichas.zip", "application/zip", on_click="ignore")
        else:
            st.download_button("Descargar PDF consolidado", contenido, "RTEM_consolidado.pdf", "application/pdf", on_click="ignore")


def main():
    st.set_page_config(page_title="Reparaciones Temporales", layout="wide")
    encabezado_rtem(st)
    if st.sidebar.button("Actualizar datos", use_container_width=True):
        cargar.clear()
    try:
        with st.spinner("Cargando reparaciones…"):
            df, actualizado = cargar(SHEET_ID, HOJA)
    except Exception:
        LOG.exception("Error al cargar Google Sheets")
        st.error("No se pudieron cargar los datos. Revisa la conexión, el nombre de la hoja y sus permisos de acceso CSV.")
        st.stop()
    claves = {"estado": columna(df, "estatus", "status", "estado"),
              "area": columna(df, "área", "area responsable"),
              "orden": columna(df, "orden", "numero de orden", "n° orden"),
              "aviso": columna(df, "aviso", "numero de aviso"),
              "emplazamiento": columna(df, "emplazamiento"),
              "geo": columna_georreferencia(df),
              "lat": columna(df, "lat", "latitud"), "lon": columna(df, "lon", "lng", "longitud")}
    faltantes = [k for k in ("estado", "orden", "aviso", "area") if claves[k] is None]
    if faltantes:
        st.warning("Columnas no reconocidas: " + ", ".join(faltantes) + ". Algunas funciones no estarán disponibles.")
    if claves["estado"]:
        c = claves["estado"]
        df[c] = df[c].map(lambda v: normalizar(v).upper() if v != VACIO else v)
    st.sidebar.header("Filtros")
    if st.sidebar.button("Limpiar filtros"):
        for key in list(st.session_state):
            if key.startswith("filtro_"):
                del st.session_state[key]
        st.rerun()
    consulta = st.sidebar.text_input("Buscar en todos los campos", key="filtro_busqueda")
    vista = df.copy()
    if consulta.strip():
        termino = normalizar(consulta)
        mascara = df.apply(lambda s: s.map(normalizar).str.contains(termino, regex=False)).any(axis=1)
        vista = vista[mascara]
    for nombre, etiqueta in (("estado", "Estatus"), ("area", "Área"), ("emplazamiento", "Emplazamiento"), ("orden", "Orden"), ("aviso", "Aviso")):
        c = claves[nombre]
        if c:
            opciones = sorted(df[c].unique(), key=normalizar)
            key = f"filtro_{nombre}"
            if key in st.session_state:
                st.session_state[key] = [v for v in st.session_state[key] if v in opciones]
            seleccion = st.sidebar.multiselect(etiqueta, opciones, key=key)
            if seleccion:
                vista = vista[vista[c].isin(seleccion)]
    st.sidebar.caption(f"Consulta: {actualizado}. Caché de hasta 5 minutos.")
    logo = recurso("logojn.png", "logo.png")
    if logo:
        st.sidebar.image(str(logo), use_container_width=True)
    a, b, c = st.columns(3)
    a.metric("Registros encontrados", len(vista))
    b.metric("Total de registros", len(df))
    c.metric("Áreas en resultados", vista[claves["area"]].replace(VACIO, pd.NA).nunique() if claves["area"] else "—")
    estadisticas, tabla, informes = st.tabs(["Resumen", "Consulta de órdenes", "Exportar"])
    with informes:
        exportacion_masiva(df, vista, claves, actualizado)
    with estadisticas:
        if vista.empty:
            st.info("No hay resultados. Modifica o limpia los filtros.")
        else:
            panel(st, px, pd, vista, claves, COLORES)
    if vista.empty:
        with tabla:
            st.info("No hay órdenes que coincidan con los filtros.")
        return
    registro = None
    with tabla:
        st.caption("Selecciona una fila para abrir su ficha técnica.")
        # Cambia la identidad del widget cuando cambia el contenido o su orden.
        huella = sha256(vista.to_json(orient="split").encode()).hexdigest()[:16]
        evento = st.dataframe(vista, hide_index=True, use_container_width=True,
                              selection_mode="single-row", on_select="rerun", key=f"tabla_{huella}")
        filas = evento.selection.rows
        if filas and 0 <= filas[0] < len(vista):
            registro = vista.iloc[filas[0]]
        elif len(vista) == 1:
            registro = vista.iloc[0]
        if registro is None:
            return
        st.divider()
        detalles, acciones = st.columns([2, 1])
        orden = registro.get(claves["orden"], VACIO)
        aviso = registro.get(claves["aviso"], VACIO)
        with detalles:
            st.subheader(f"Ficha técnica · Orden {orden}")
            st.table(pd.DataFrame({"Campo": registro.index, "Valor": registro.values}))
        with acciones:
            estado = registro.get(claves["estado"], VACIO)
            color = COLORES.get(normalizar(estado).upper(), "#005ce6")
            st.markdown(f'<div style="border:2px solid {color};padding:16px;border-radius:10px"><b>Estatus</b><br>{escape(estado)}</div>', unsafe_allow_html=True)
            st.write("")
            st.link_button("Abrir carpeta de evidencias", DRIVE, use_container_width=True)
            termino = orden if orden != VACIO else aviso
            if termino != VACIO:
                st.link_button(f"Buscar {termino} en Drive", "https://drive.google.com/drive/u/0/search?" + urlencode({"q": termino}), use_container_width=True)
                st.caption("La búsqueda abarca todo tu Drive; el botón anterior abre la carpeta configurada.")
            identidad = identidad_registro(registro)
            ubicacion = ubicacion_registro(registro, claves)
            mapa, mapa_valido = mapa_de_ficha(ubicacion, identidad)
            try:
                contenido = generar_pdf(registro, claves, actualizado, mapa=mapa) if mapa_valido else None
            except Exception:
                LOG.exception("Error al generar PDF")
                st.error("No se pudo generar el PDF. El resto de la ficha sigue disponible.")
            else:
                nombre = re.sub(r"[^\w-]+", "_", str(orden))[:80]
                if contenido is not None:
                    st.caption(f'Contenido del PDF: mapa {"incluido (puede aparecer en la página siguiente)" if mapa else "no adjuntado"}.')
                    version_pdf = sha256(contenido).hexdigest()[:12]
                    st.download_button("📄 Descargar ficha PDF", contenido, file_name=f"Ficha_OT_{nombre}_{version_pdf}.pdf", mime="application/pdf", key=f'pdf_{identidad}_{version_pdf}', use_container_width=True)
                else:
                    st.info('Reemplaza o elimina la imagen inválida para descargar la ficha.')
            foto = st.file_uploader("Vista previa de evidencia", type=["png", "jpg", "jpeg"], key=f"foto_{identidad}")
            st.caption("La imagen de evidencia es temporal: no se guarda en Drive ni se incluye en el PDF. Para incorporar el mapa usa el campo Subir captura del mapa.")
            if foto:
                st.image(foto, caption=f"Evidencia · {termino}", use_container_width=True)
            if ubicacion is not None:
                lat, lon = ubicacion
                st.link_button("🗺️ Abrir en Google Maps", "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": f"{lat},{lon}"}), use_container_width=True)
            elif claves["geo"] or (claves["lat"] and claves["lon"]):
                st.caption("Este registro no tiene coordenadas decimales válidas.")


if __name__ == "__main__":
    main()
