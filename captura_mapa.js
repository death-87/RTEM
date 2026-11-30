export default function ({ parentElement, data, setStateValue }) {
  const mapa = parentElement.querySelector("iframe");
  const boton = parentElement.querySelector("button");
  const estado = parentElement.querySelector("[role=status]");
  if (mapa.getAttribute("src") !== data.url) mapa.src = data.url;

  boton.onclick = async () => {
    const dispositivos = navigator.mediaDevices;
    if (!dispositivos?.getDisplayMedia || !globalThis.CropTarget?.fromElement) {
      estado.textContent = "Abre RTEM en Chrome o Edge de escritorio para capturar el mapa.";
      return;
    }

    if (document.featurePolicy?.allowsFeature("display-capture") === false) {
      estado.textContent = "Abre RTEM en su propia pestaña para permitir la captura del mapa.";
      return;
    }

    let flujo;
    boton.disabled = true;
    estado.textContent = "Selecciona esta pestaña de RTEM en la ventana de Chrome o Edge.";
    try {
      flujo = await dispositivos.getDisplayMedia({
        video: { displaySurface: "browser" },
        audio: false,
        preferCurrentTab: true,
        selfBrowserSurface: "include",
      });
      const pista = flujo.getVideoTracks()[0];
      if (!pista?.cropTo) {
        throw new Error("Selecciona la pestaña de RTEM y usa una versión actual de Chrome o Edge.");
      }

      mapa.scrollIntoView({ block: "center", behavior: "instant" });
      try {
        // Chrome solo aplica este recorte si el mapa pertenece a la pestaña capturada.
        await pista.cropTo(await CropTarget.fromElement(mapa));
      } catch {
        throw new Error("Selecciona la pestaña donde está abierta RTEM para recortar el mapa.");
      }

      const video = document.createElement("video");
      video.muted = true;
      video.srcObject = flujo;
      await video.play();

      const lienzo = document.createElement("canvas");
      lienzo.width = video.videoWidth;
      lienzo.height = video.videoHeight;
      lienzo.getContext("2d").drawImage(video, 0, 0);
      setStateValue("captura", lienzo.toDataURL("image/png").split(",")[1]);
      estado.textContent = "Captura lista para el PDF.";
    } catch (error) {
      estado.textContent = error.name === "NotAllowedError"
        ? "La captura fue cancelada o el navegador bloqueó el permiso."
        : error.message || "No se pudo capturar el mapa.";
    } finally {
      flujo?.getTracks().forEach(pista => pista.stop());
      boton.disabled = false;
    }
  };
}
