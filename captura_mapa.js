export default function ({ parentElement, data, setStateValue }) {
  const mapa = parentElement.querySelector("iframe");
  const boton = parentElement.querySelector("button");
  const estado = parentElement.querySelector("[role=status]");
  if (mapa.getAttribute("src") !== data.url) mapa.src = data.url;

  boton.onclick = async () => {
    const dispositivos = navigator.mediaDevices;
    if (!dispositivos?.getDisplayMedia || !dispositivos.setCaptureHandleConfig) {
      estado.textContent = "Abre RTEM en Chrome o Edge de escritorio para capturar el mapa.";
      return;
    }

    let flujo;
    boton.disabled = true;
    estado.textContent = "Selecciona esta pestaña de RTEM en la ventana de Chrome o Edge.";
    try {
      const identificador = crypto.randomUUID();
      dispositivos.setCaptureHandleConfig({ handle: identificador, permittedOrigins: [location.origin] });
      flujo = await dispositivos.getDisplayMedia({
        video: { displaySurface: "browser" },
        audio: false,
        preferCurrentTab: true,
        selfBrowserSurface: "include",
      });
      const pista = flujo.getVideoTracks()[0];
      if (pista.getCaptureHandle?.()?.handle !== identificador) {
        throw new Error("Selecciona la pestaña donde está abierta RTEM.");
      }

      mapa.scrollIntoView({ block: "center", behavior: "instant" });
      const video = document.createElement("video");
      video.muted = true;
      video.srcObject = flujo;
      await video.play();
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));

      const rect = mapa.getBoundingClientRect();
      const ancho = window.innerWidth;
      const alto = window.innerHeight;
      if (rect.top < 0 || rect.left < 0 || rect.bottom > alto || rect.right > ancho) {
        throw new Error("Amplía la ventana para que se vea el mapa completo e inténtalo otra vez.");
      }
      const escalaX = video.videoWidth / ancho;
      const escalaY = video.videoHeight / alto;
      const lienzo = document.createElement("canvas");
      lienzo.width = Math.round(rect.width * escalaX);
      lienzo.height = Math.round(rect.height * escalaY);
      lienzo.getContext("2d").drawImage(
        video, rect.left * escalaX, rect.top * escalaY,
        rect.width * escalaX, rect.height * escalaY, 0, 0, lienzo.width, lienzo.height,
      );
      setStateValue("captura", lienzo.toDataURL("image/png").split(",")[1]);
      estado.textContent = "Captura lista para el PDF.";
    } catch (error) {
      estado.textContent = error.name === "NotAllowedError"
        ? "La captura fue cancelada o el navegador bloqueó el permiso."
        : error.message || "No se pudo capturar el mapa.";
    } finally {
      flujo?.getTracks().forEach(pista => pista.stop());
      dispositivos.setCaptureHandleConfig({ handle: "", permittedOrigins: [] });
      boton.disabled = false;
    }
  };
}
