"""Imagen de ubicación compartida por la vista previa y la ficha PDF."""
from io import BytesIO
import math
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw
import streamlit as st

from diseno import preparar_mapa

TAMANO_TESELA = 256
ZOOM = 16


@st.cache_data(ttl=86400, max_entries=512, show_spinner=False)
def tesela(x, y):
    url = f'https://tile.openstreetmap.org/{ZOOM}/{x}/{y}.png'
    solicitud = Request(url, headers={'User-Agent': 'RTEM/1.0 (https://github.com/death-87/RTEM)'})
    with urlopen(solicitud, timeout=3) as respuesta:
        return respuesta.read()


def imagen_mapa(lat, lon):
    """Centra el marcador en una imagen de OpenStreetMap con créditos visibles."""
    if not (-85.05112878 <= lat <= 85.05112878 and -180 <= lon <= 180):
        raise ValueError('Coordenadas fuera del mapa base.')
    total = 2 ** ZOOM
    mundo = total * TAMANO_TESELA
    x = round((lon + 180) / 360 * mundo)
    y = round((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * mundo)
    ancho, alto = 512, 320
    izquierda, arriba = x - ancho // 2, y - alto // 2
    imagen = Image.new('RGB', (ancho, alto), '#edf1f4')
    for columna in range(izquierda // TAMANO_TESELA, (izquierda + ancho - 1) // TAMANO_TESELA + 1):
        for fila in range(max(0, arriba // TAMANO_TESELA),
                          min(total, (arriba + alto - 1) // TAMANO_TESELA + 1)):
            with Image.open(BytesIO(tesela(columna % total, fila))) as pieza:
                imagen.paste(pieza.convert('RGB'),
                             (columna * TAMANO_TESELA - izquierda, fila * TAMANO_TESELA - arriba))
    dibujo = ImageDraw.Draw(imagen)
    cx, cy = ancho // 2, alto // 2
    dibujo.polygon([(cx - 9, cy - 13), (cx + 9, cy - 13), (cx, cy)], fill='#b91c1c', outline='white')
    dibujo.ellipse((cx - 11, cy - 29, cx + 11, cy - 7), fill='#b91c1c', outline='white', width=2)
    dibujo.ellipse((cx - 3, cy - 21, cx + 3, cy - 15), fill='white')
    credito = '© OpenStreetMap contributors · openstreetmap.org/copyright'
    dibujo.rectangle((0, alto - 21, ancho, alto), fill='white')
    dibujo.text((6, alto - 17), credito, fill='#1f2937')
    salida = BytesIO()
    imagen.save(salida, format='PNG')
    return salida.getvalue()


def mapa_para_pdf(ubicacion, identidad):
    st.markdown('#### MAPAS')
    captura = st.file_uploader('Subir captura del mapa', type=['png', 'jpg', 'jpeg'],
                              key=f'mapa_{identidad}')
    st.caption('Opcional · PNG o JPG, máximo 10 MB. La captura reemplaza la imagen automática en el PDF.')
    if captura is not None:
        try:
            mapa = preparar_mapa(captura.getvalue())
        except ValueError as exc:
            st.error(str(exc))
            return None, False
    elif ubicacion is not None:
        try:
            mapa = imagen_mapa(*ubicacion)
        except (OSError, ValueError):
            st.warning('No se pudo cargar la imagen automática. Puedes adjuntar una captura para incluirla en el PDF.')
            return None, True
    else:
        return None, True
    st.image(mapa, caption='Esta imagen se incluirá en el PDF', use_container_width=True)
    return mapa, True
