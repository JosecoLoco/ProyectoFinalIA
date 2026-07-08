"""Pipeline completo: video MP4 -> detección/seguimiento -> alertas -> salidas.

Usa YOLOv8 (preentrenado en COCO) para detectar vehículos, ByteTrack para
mantener la identidad de cada vehículo entre frames y el
:class:`~src.colision.AnalizadorColisiones` para decidir cuándo hay un
choque o un casi-choque. Genera:

  * un video anotado (cajas, trayectorias y banner de alerta),
  * un reporte JSON con todos los eventos,
  * alertas en consola en el instante en que se detectan.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import cv2

from .colision import AnalizadorColisiones, Evento
from .deteccion import crear_rastreador

COLOR_NORMAL = (80, 200, 80)     # verde
COLOR_CASI = (0, 165, 255)       # naranja
COLOR_CHOQUE = (40, 40, 230)     # rojo
DURACION_RESALTADO_SEG = 3.0     # cuánto tiempo se resalta un evento en pantalla


class DetectorAccidentes:
    """Analiza un video y produce el video anotado + reporte de eventos."""

    def __init__(self, backend: str = "auto", modelo: str = "yolov8n.pt",
                 confianza: float = 0.30, dispositivo: str | None = None,
                 **umbrales) -> None:
        self.rastreador = crear_rastreador(backend, modelo=modelo,
                                           confianza=confianza,
                                           dispositivo=dispositivo)
        self.umbrales = umbrales

    # ------------------------------------------------------------------ #
    def analizar(
        self,
        ruta_video: str | Path,
        carpeta_salida: str | Path = "resultados",
        progreso=None,
    ) -> dict:
        """Procesa `ruta_video` y devuelve el resumen del análisis.

        `progreso` es un callback opcional ``f(frame_actual, total_frames)``.
        """
        ruta_video = Path(ruta_video)
        carpeta_salida = Path(carpeta_salida)
        carpeta_salida.mkdir(parents=True, exist_ok=True)

        captura = cv2.VideoCapture(str(ruta_video))
        if not captura.isOpened():
            raise ValueError(f"No se pudo abrir el video: {ruta_video}")

        fps = captura.get(cv2.CAP_PROP_FPS) or 30.0
        if fps <= 1:
            fps = 30.0
        ancho = int(captura.get(cv2.CAP_PROP_FRAME_WIDTH))
        alto = int(captura.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total = int(captura.get(cv2.CAP_PROP_FRAME_COUNT)) or 0

        nombre = ruta_video.stem
        ruta_anotado = carpeta_salida / f"{nombre}_analizado.mp4"
        ruta_reporte = carpeta_salida / f"{nombre}_reporte.json"
        escritor = cv2.VideoWriter(
            str(ruta_anotado), cv2.VideoWriter_fourcc(*"mp4v"), fps, (ancho, alto)
        )

        analizador = AnalizadorColisiones(fps=fps, **self.umbrales)
        resaltados: list[dict] = []   # eventos activos para dibujar
        trayectorias: dict[int, list] = {}
        inicio = time.time()
        idx = -1

        while True:
            ok, frame = captura.read()
            if not ok:
                break
            idx += 1

            detecciones = self.rastreador.procesar(frame)
            eventos = analizador.update(idx, detecciones)
            for ev in eventos:
                resaltados.append({"evento": ev, "hasta": idx + int(DURACION_RESALTADO_SEG * fps)})
                self._alerta_consola(ev)

            self._dibujar(frame, idx, fps, detecciones, trayectorias, resaltados, analizador)
            escritor.write(frame)

            if progreso and total:
                progreso(idx + 1, total)

        # Casi-choques que quedaron pendientes al acabar el video
        for ev in analizador.finalizar():
            self._alerta_consola(ev)

        captura.release()
        escritor.release()

        resumen = {
            "video": ruta_video.name,
            "backend": self.rastreador.nombre,
            "frames_procesados": idx + 1,
            "fps": round(fps, 2),
            "duracion_seg": round((idx + 1) / fps, 2),
            "tiempo_analisis_seg": round(time.time() - inicio, 1),
            "choques": sum(1 for e in analizador.eventos if e.tipo == "choque"),
            "casi_choques": sum(1 for e in analizador.eventos if e.tipo == "casi_choque"),
            "eventos": [e.como_dict() for e in analizador.eventos],
            "video_anotado": str(ruta_anotado),
            "reporte": str(ruta_reporte),
        }
        ruta_reporte.write_text(json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8")
        return resumen

    # ------------------------------------------------------------------ #
    #  Dibujo y alertas
    # ------------------------------------------------------------------ #
    @staticmethod
    def _alerta_consola(ev: Evento) -> None:
        etiqueta = "🚨 ACCIDENTE" if ev.tipo == "choque" else "⚠️  CASI-CHOQUE"
        print(f"{etiqueta} | t={ev.tiempo_seg:.1f}s | vehículos {ev.ids} | "
              f"confianza={ev.puntuacion:.2f} | {ev.detalle}")

    def _dibujar(self, frame, idx, fps, detecciones, trayectorias, resaltados, analizador) -> None:
        resaltados[:] = [r for r in resaltados if r["hasta"] >= idx]
        ids_choque = {v for r in resaltados if r["evento"].tipo == "choque" for v in r["evento"].ids}
        ids_casi = {v for r in resaltados if r["evento"].tipo == "casi_choque" for v in r["evento"].ids}

        for vid, (x1, y1, x2, y2) in detecciones:
            if vid in ids_choque:
                color, etiqueta = COLOR_CHOQUE, f"ID {vid} CHOQUE"
            elif vid in ids_casi:
                color, etiqueta = COLOR_CASI, f"ID {vid} RIESGO"
            else:
                color, etiqueta = COLOR_NORMAL, f"ID {vid}"
            p1, p2 = (int(x1), int(y1)), (int(x2), int(y2))
            cv2.rectangle(frame, p1, p2, color, 2)
            cv2.putText(frame, etiqueta, (p1[0], max(15, p1[1] - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

            # Trayectoria reciente del vehículo
            cx, cy = int((x1 + x2) / 2), int((y1 + y2) / 2)
            trayectorias.setdefault(vid, []).append((cx, cy))
            puntos = trayectorias[vid][-40:]
            for a, b in zip(puntos, puntos[1:]):
                cv2.line(frame, a, b, color, 1)

        # Banner superior con el estado actual
        alto_banner = 46
        if any(r["evento"].tipo == "choque" for r in resaltados):
            ev = next(r["evento"] for r in resaltados if r["evento"].tipo == "choque")
            texto = f"!! ACCIDENTE DETECTADO !!  t={ev.tiempo_seg:.1f}s  vehiculos {ev.ids}"
            color_banner = COLOR_CHOQUE
        elif any(r["evento"].tipo == "casi_choque" for r in resaltados):
            ev = next(r["evento"] for r in resaltados if r["evento"].tipo == "casi_choque")
            texto = f"ALERTA: CASI-CHOQUE  t={ev.tiempo_seg:.1f}s  vehiculos {ev.ids}"
            color_banner = COLOR_CASI
        else:
            texto = f"Monitoreando... t={idx / fps:.1f}s  vehiculos: {len(detecciones)}"
            color_banner = (60, 60, 60)

        superpuesto = frame.copy()
        cv2.rectangle(superpuesto, (0, 0), (frame.shape[1], alto_banner), color_banner, -1)
        cv2.addWeighted(superpuesto, 0.65, frame, 0.35, 0, frame)
        cv2.putText(frame, texto, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.75,
                    (255, 255, 255), 2)

        # Contador acumulado de eventos en la esquina
        resumen = (f"Choques: {sum(1 for e in analizador.eventos if e.tipo == 'choque')}  "
                   f"Casi-choques: {sum(1 for e in analizador.eventos if e.tipo == 'casi_choque')}")
        cv2.putText(frame, resumen, (12, frame.shape[0] - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
