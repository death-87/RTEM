"""Vista de Google Maps y captura para la ficha PDF."""
import shutil
from urllib.parse import urlencode

import streamlit as st

from diseno import preparar_mapa

ANCHO_CAPTURA = 1000
ALTO_CAPTURA = 600


def url_mapa(ubicacion):
    lat, lon = ubicacion
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError('Coordenadas fuera del mapa.')
    return 'https://maps.google.com/maps?' + urlencode({
        'q': f'{lat},{lon}', 'hl': 'es', 'z': 16, 'output': 'embed',
    })


def capturar_mapa(url):
    from playwright.sync_api import sync_playwright

    ejecutable = shutil.which('chromium') or shutil.which('google-chrome')
    if ejecutable is None:
        raise RuntimeError('El servidor necesita Chromium para capturar el mapa.')
    with sync_playwright() as playwright:
        navegador = playwright.chromium.launch(executable_path=ejecutable, timeout=8000)
        try:
            pagina = navegador.new_page(
                viewport={'width': ANCHO_CAPTURA, 'height': ALTO_CAPTURA},
                device_scale_factor=1, locale='es-CL',
            )
            respuesta = pagina.goto(url, wait_until='domcontentloaded', timeout=10000)
            if respuesta is None or not respuesta.ok:
                raise RuntimeError('Google Maps no devolvió el mapa.')
            pagina.wait_for_function("""() => {
                const superficies = document.querySelectorAll('canvas, img');
                return Array.from(superficies).some(elemento => {
                    const rect = elemento.getBoundingClientRect();
                    if (!elemento.checkVisibility() || !rect.width || !rect.height) return false;
                    if (elemento.tagName === 'CANVAS') {
                        return rect.width >= 300 && rect.height >= 200;
                    }
                    return elemento.complete && elemento.naturalWidth >= 128 &&
                           /\\/(?:maps\\/)?(?:vt|kh)(?:[/?]|$)/.test(elemento.src);
                });
            }""", timeout=10000)
            pagina.wait_for_load_state('networkidle', timeout=7000)
            return preparar_mapa(pagina.screenshot(timeout=5000))
        finally:
            navegador.close()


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
        url = url_mapa(ubicacion)
        st.components.v1.iframe(url, height=350, scrolling=False)
        clave = f'captura_google_{identidad}'
        if st.button('Capturar Google Maps para el PDF', key=f'boton_{clave}'):
            from playwright.sync_api import Error as ErrorPlaywright

            with st.spinner('Capturando Google Maps…'):
                try:
                    st.session_state[clave] = capturar_mapa(url)
                except (ErrorPlaywright, OSError, RuntimeError, ValueError):
                    st.warning('No se pudo capturar Google Maps. Puedes volver a intentar o adjuntar una captura.')
        mapa = st.session_state.get(clave)
    else:
        mapa = None
    if mapa is not None:
        st.image(mapa, caption='Esta imagen se incluirá en el PDF', use_container_width=True)
    return mapa, True
