"""Exportación de fichas RTEM por lote."""
from collections import Counter
from io import BytesIO
import logging
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen
from zipfile import ZipFile

from pypdf import PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

from diseno import preparar_mapa

LOG = logging.getLogger(__name__)


def solicitar_mapa(ubicacion, clave):
    lat, lon = ubicacion
    punto = f'{lat:.6f},{lon:.6f}'
    parametros = urlencode({
        'center': punto, 'zoom': 16, 'size': '600x360', 'scale': 2,
        'maptype': 'hybrid', 'language': 'es', 'markers': f'color:red|{punto}', 'key': clave,
    })
    with urlopen('https://maps.googleapis.com/maps/api/staticmap?' + parametros, timeout=8) as respuesta:
        if respuesta.headers.get('X-Staticmap-API-Warning'):
            raise ValueError('La imagen de Google Maps contiene advertencias.')
        return preparar_mapa(respuesta.read(10 * 1024 * 1024 + 1))


def explicar_error_mapa(exc):
    if isinstance(exc, HTTPError):
        if exc.code in (401, 403):
            return f'Google rechazó la clave (HTTP {exc.code}). Revisa la facturación, Maps Static API y las restricciones de la clave.'
        if exc.code == 429:
            return 'Google indicó que se alcanzó una cuota de Maps Static API (HTTP 429).'
        return f'Google no pudo entregar el mapa (HTTP {exc.code}).'
    if isinstance(exc, OSError):
        return 'Streamlit no pudo conectarse a Google Maps o la solicitud tardó demasiado.'
    return 'Google no devolvió una imagen de mapa utilizable.'


def exportar(registros, claves, actualizado, formato, generar_pdf, progreso, clave=''):
    archivo = BytesIO()
    conteo = Counter()
    mapas_solicitados = {}
    servicio_disponible = bool(clave)
    aviso_google = None
    es_zip = formato == 'ZIP de fichas'
    escritor = ZipFile(archivo, 'w') if es_zip else PdfWriter()
    try:
        for numero, (registro, ubicacion, mapa) in enumerate(registros, 1):
            if mapa is None and ubicacion is not None:
                if ubicacion not in mapas_solicitados and servicio_disponible:
                    mapas_solicitados[ubicacion] = None
                    try:
                        mapas_solicitados[ubicacion] = solicitar_mapa(ubicacion, clave)
                    except (OSError, ValueError) as exc:
                        aviso_google = explicar_error_mapa(exc)
                        LOG.warning('%s', aviso_google)
                        if isinstance(exc, HTTPError) and exc.code in (400, 401, 403, 429):
                            servicio_disponible = False
                mapa = mapas_solicitados.get(ubicacion)
            conteo['con_mapa' if mapa else 'sin_mapa'] += 1
            if not mapa and ubicacion is None:
                conteo['sin_coordenadas'] += 1
            pdf = generar_pdf(registro, claves, actualizado, mapa=mapa)
            if es_zip:
                orden = registro.get(claves['orden'], '') or 'sin_orden'
                nombre = re.sub(r'[^\w-]+', '_', str(orden))[:80]
                escritor.writestr(f'{numero:04d}_Ficha_OT_{nombre}.pdf', pdf)
            else:
                escritor.append(BytesIO(pdf))
            progreso(numero)
        if not es_zip:
            portada = BytesIO()
            caratula = Canvas(portada, pagesize=letter)
            caratula.setFillColor('#1E3A8A')
            caratula.setFont('Helvetica-Bold', 15)
            caratula.drawString(42, 735, 'INFORME CONSOLIDADO DE REPARACIONES TEMPORALES')
            caratula.setFillColor('#1F2937')
            caratula.setFont('Helvetica', 11)
            caratula.drawString(42, 705, f'Consulta de datos: {actualizado}')
            caratula.drawString(42, 683, f'Reparaciones: {len(registros)}')
            caratula.drawString(42, 661, f'Fichas con mapa: {conteo["con_mapa"]}   |   Sin mapa: {conteo["sin_mapa"]}')
            caratula.save()
            escritor.merge(0, portada)
            escritor.write(archivo)
    finally:
        escritor.close()
    return archivo.getvalue(), conteo, aviso_google
