"""Vista de Google Maps y captura para la ficha PDF."""
from base64 import b64decode
from pathlib import Path
from urllib.parse import urlencode

import streamlit as st

from diseno import preparar_mapa

captura_en_pestana = st.components.v2.component(
    'rtem_captura_google_maps',
    html='''<iframe title="Google Maps" loading="eager"></iframe>
            <button type="button">Capturar Google Maps para el PDF</button>
            <div role="status"></div>''',
    css='''iframe { display: block; width: 100%; height: 350px; border: 0; }
           button { margin: 8px 0; padding: 6px 12px; cursor: pointer; }''',
    js=Path(__file__).with_name('captura_mapa.js').read_text(encoding='utf-8'),
)


def url_mapa(ubicacion):
    lat, lon = ubicacion
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError('Coordenadas fuera del mapa.')
    return 'https://maps.google.com/maps?' + urlencode({
        'q': f'{lat},{lon}', 'hl': 'es', 'z': 16, 'output': 'embed',
    })


def mapa_para_pdf(ubicacion, identidad):
    st.markdown('#### MAPAS')
    captura = st.file_uploader('Subir captura del mapa', type=['png', 'jpg', 'jpeg'],
                              key=f'mapa_{identidad}')
    if captura is not None:
        try:
            mapa = preparar_mapa(captura.getvalue())
        except ValueError as exc:
            st.error(str(exc))
            return None, False
    elif ubicacion is not None:
        resultado = captura_en_pestana(
            data={'url': url_mapa(ubicacion)}, key=f'captura_google_{identidad}',
            default={'captura': None}, on_captura_change=lambda: None,
        )
        mapa = None
        if resultado.captura:
            try:
                mapa = preparar_mapa(b64decode(resultado.captura, validate=True))
            except ValueError:
                st.warning('No se pudo leer la captura. Vuelve a capturar el mapa o adjunta una imagen.')
    else:
        mapa = None
    if mapa is not None:
        st.image(mapa, caption='Esta imagen se incluirá en el PDF', use_container_width=True)
    return mapa, True
