"""Backends de detección + seguimiento de vehículos.

Se ofrecen dos backends intercambiables; ambos devuelven, por cada frame,
una lista de ``(id_vehiculo, (x1, y1, x2, y2))``:

  * ``yolo``    -> YOLOv8 preentrenado en COCO + seguimiento ByteTrack.
                   Es el backend recomendado (más preciso y robusto), pero
                   requiere ``ultralytics`` y descargar los pesos la primera vez.
  * ``clasico`` -> Sustracción de fondo MOG2 + análisis de contornos +
                   rastreador por IoU. No requiere modelos ni internet;
                   funciona bien con cámaras de vigilancia fijas.

``crear_rastreador("auto")`` intenta YOLO y, si no está disponible,
cae automáticamente al backend clásico.
"""

from __future__ import annotations

import cv2
import numpy as np

Caja = tuple[float, float, float, float]


def _fraccion_cubierta(pista: Caja, det: Caja) -> float:
    """Fracción del área de `pista` cubierta por `det` (1 = absorbida)."""
    x1, y1 = max(pista[0], det[0]), max(pista[1], det[1])
    x2, y2 = min(pista[2], det[2]), min(pista[3], det[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area = (pista[2] - pista[0]) * (pista[3] - pista[1])
    return inter / area if area > 0 else 0.0

# Clases COCO que corresponden a vehículos (backend YOLO)
CLASES_VEHICULO = [2, 3, 5, 7]  # car, motorcycle, bus, truck


# ---------------------------------------------------------------------- #
#  Backend YOLOv8 + ByteTrack
# ---------------------------------------------------------------------- #
class RastreadorYOLO:
    """Detección con YOLOv8 y seguimiento con ByteTrack (vía ultralytics)."""

    nombre = "yolo"

    def __init__(self, modelo: str = "yolov8n.pt", confianza: float = 0.30,
                 dispositivo: str | None = None) -> None:
        from ultralytics import YOLO  # importación diferida (carga pesada)

        self.modelo = YOLO(modelo)
        self.confianza = confianza
        self.dispositivo = dispositivo

    def procesar(self, frame: np.ndarray) -> list[tuple[int, Caja]]:
        resultados = self.modelo.track(
            frame,
            persist=True,
            classes=CLASES_VEHICULO,
            conf=self.confianza,
            tracker="bytetrack.yaml",
            device=self.dispositivo,
            verbose=False,
        )
        r = resultados[0]
        detecciones: list[tuple[int, Caja]] = []
        if r.boxes is not None and r.boxes.id is not None:
            cajas = r.boxes.xyxy.cpu().numpy()
            ids = r.boxes.id.int().cpu().numpy()
            for vid, caja in zip(ids, cajas):
                detecciones.append((int(vid), tuple(float(v) for v in caja)))
        return detecciones


# ---------------------------------------------------------------------- #
#  Backend clásico: sustracción de fondo + rastreador IoU
# ---------------------------------------------------------------------- #
def _iou(a: Caja, b: Caja) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0:
        return 0.0
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return inter / (area_a + area_b - inter)


class _RastreadorIoU:
    """Rastreador multi-objeto simple: asocia detecciones a pistas por IoU
    y, en su defecto, por cercanía de centroides.

    Maneja explícitamente las FUSIONES de blobs (dos vehículos tan cerca que
    la sustracción de fondo los ve como uno solo, p. ej. durante un choque):
    si una detección cubre a dos o más pistas, cada pista conserva su propio
    tamaño de caja y avanza según su velocidad estimada, restringida al
    interior del blob fusionado. Así, en un cruce cercano ambas pistas siguen
    su curso, mientras que en un choque real la pista queda retenida dentro
    del blob y su frenada brusca es visible para el análisis de colisiones.
    """

    def __init__(self, iou_min: float = 0.15, max_perdidos: int = 12,
                 dist_max_rel: float = 1.2) -> None:
        self.iou_min = iou_min
        self.max_perdidos = max_perdidos
        self.dist_max_rel = dist_max_rel
        self._pistas: dict[int, dict] = {}  # id -> {caja, vel, perdidos}
        self._siguiente_id = 1

    @staticmethod
    def _centro(c: Caja) -> tuple[float, float]:
        return (c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0

    def _nueva_pista(self, caja: Caja) -> int:
        pid = self._siguiente_id
        self._siguiente_id += 1
        self._pistas[pid] = {"caja": caja, "vel": (0.0, 0.0), "perdidos": 0}
        return pid

    def _mover_pista(self, pid: int, nueva_caja: Caja) -> None:
        pista = self._pistas[pid]
        cx0, cy0 = self._centro(pista["caja"])
        cx1, cy1 = self._centro(nueva_caja)
        # Velocidad suavizada (media móvil exponencial)
        vx, vy = pista["vel"]
        pista["vel"] = (0.5 * vx + 0.5 * (cx1 - cx0), 0.5 * vy + 0.5 * (cy1 - cy0))
        pista["caja"] = nueva_caja
        pista["perdidos"] = 0

    def _avance_confinado(self, pid: int, limite: Caja) -> Caja:
        """La pista avanza con su velocidad estimada pero sin salir de `limite`
        (el blob fusionado que la contiene)."""
        pista = self._pistas[pid]
        x1, y1, x2, y2 = pista["caja"]
        w, h = x2 - x1, y2 - y1
        vx, vy = pista["vel"]
        cx, cy = (x1 + x2) / 2 + vx, (y1 + y2) / 2 + vy
        # Confinar el centro para que la caja quede dentro del blob
        if limite[2] - limite[0] > w:
            cx = min(max(cx, limite[0] + w / 2), limite[2] - w / 2)
        else:
            cx = (limite[0] + limite[2]) / 2
        if limite[3] - limite[1] > h:
            cy = min(max(cy, limite[1] + h / 2), limite[3] - h / 2)
        else:
            cy = (limite[1] + limite[3]) / 2
        return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)

    def update(self, cajas: list[Caja]) -> list[tuple[int, Caja]]:
        previas = {pid: p["caja"] for pid, p in self._pistas.items()}
        libres = list(range(len(cajas)))
        asignaciones: dict[int, int] = {}  # id_pista -> índice de caja

        # 1) Asociación codiciosa por IoU (de mayor a menor solapamiento)
        candidatos = []
        for pid, caja_previa in previas.items():
            for i in libres:
                s = _iou(caja_previa, cajas[i])
                if s >= self.iou_min:
                    candidatos.append((s, pid, i))
        for _s, pid, i in sorted(candidatos, reverse=True):
            if pid not in asignaciones and i in libres:
                asignaciones[pid] = i
                libres.remove(i)

        # 2) Asociación por centroide para pistas que quedaron sin pareja
        for pid, caja_previa in previas.items():
            if pid in asignaciones or not libres:
                continue
            cx, cy = self._centro(caja_previa)
            diag = float(np.hypot(caja_previa[2] - caja_previa[0],
                                  caja_previa[3] - caja_previa[1]))
            mejor, mejor_d = None, self.dist_max_rel * diag
            for i in libres:
                nx, ny = self._centro(cajas[i])
                d = float(np.hypot(nx - cx, ny - cy))
                if d < mejor_d:
                    mejor, mejor_d = i, d
            if mejor is not None:
                asignaciones[pid] = mejor
                libres.remove(mejor)

        # 3) Detectar fusiones: detecciones que cubren a 2 o más pistas
        cubiertas_por: dict[int, list[int]] = {}
        for i in set(asignaciones.values()):
            pids = [pid for pid, caja_previa in previas.items()
                    if (pid not in asignaciones or asignaciones[pid] == i)
                    and _fraccion_cubierta(caja_previa, cajas[i]) > 0.5]
            if len(pids) >= 2:
                cubiertas_por[i] = pids

        # 4) Actualizar pistas
        en_fusion: set[int] = set()
        for i, pids in cubiertas_por.items():
            for pid in pids:
                en_fusion.add(pid)
                self._mover_pista(pid, self._avance_confinado(pid, cajas[i]))

        for pid in list(self._pistas):
            if pid in en_fusion:
                continue
            if pid in asignaciones:
                self._mover_pista(pid, tuple(map(float, cajas[asignaciones[pid]])))
            else:
                self._pistas[pid]["perdidos"] += 1
                if self._pistas[pid]["perdidos"] > self.max_perdidos:
                    del self._pistas[pid]

        # 5) Crear pistas nuevas con las detecciones restantes
        for i in libres:
            asignaciones[self._nueva_pista(tuple(map(float, cajas[i])))] = i

        return [(pid, tuple(map(float, p["caja"])))
                for pid, p in self._pistas.items() if p["perdidos"] == 0]


class RastreadorClasico:
    """Vehículos como "blobs" en movimiento: MOG2 + contornos + rastreador IoU.

    Pensado para cámaras de vigilancia fijas. No distingue clases de objetos,
    pero no necesita modelos preentrenados ni GPU.
    """

    nombre = "clasico"

    def __init__(self, area_min_frac: float = 0.0008, area_max_frac: float = 0.25,
                 frames_calentamiento: int = 45) -> None:
        self.area_min_frac = area_min_frac
        self.area_max_frac = area_max_frac
        self.frames_calentamiento = frames_calentamiento
        self._frames_vistos = 0
        self._mog = cv2.createBackgroundSubtractorMOG2(
            history=300, varThreshold=32, detectShadows=True)
        self._nucleo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        self._rastreador = _RastreadorIoU()

    def procesar(self, frame: np.ndarray) -> list[tuple[int, Caja]]:
        mascara = self._mog.apply(frame)
        # El modelo de fondo necesita unos frames para estabilizarse: durante
        # el calentamiento no se reportan detecciones (serían puro ruido).
        self._frames_vistos += 1
        if self._frames_vistos <= self.frames_calentamiento:
            return []
        # Las sombras se marcan con 127: se descartan
        _, mascara = cv2.threshold(mascara, 200, 255, cv2.THRESH_BINARY)
        mascara = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, self._nucleo)
        mascara = cv2.morphologyEx(mascara, cv2.MORPH_CLOSE, self._nucleo, iterations=2)

        area_frame = frame.shape[0] * frame.shape[1]
        contornos, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL,
                                        cv2.CHAIN_APPROX_SIMPLE)
        cajas: list[Caja] = []
        for c in contornos:
            x, y, w, h = cv2.boundingRect(c)
            area = w * h
            if not (self.area_min_frac * area_frame <= area <= self.area_max_frac * area_frame):
                continue
            proporcion = w / h if h else 0
            if not (0.25 <= proporcion <= 5.0):
                continue
            cajas.append((float(x), float(y), float(x + w), float(y + h)))

        return self._rastreador.update(cajas)


# ---------------------------------------------------------------------- #
#  Fábrica
# ---------------------------------------------------------------------- #
def crear_rastreador(backend: str = "auto", modelo: str = "yolov8n.pt",
                     confianza: float = 0.30, dispositivo: str | None = None):
    """Crea el rastreador del backend pedido ("yolo", "clasico" o "auto")."""
    backend = backend.lower()
    if backend not in {"auto", "yolo", "clasico"}:
        raise ValueError(f"Backend desconocido: {backend}")

    if backend in {"auto", "yolo"}:
        try:
            return RastreadorYOLO(modelo=modelo, confianza=confianza,
                                  dispositivo=dispositivo)
        except Exception as exc:  # noqa: BLE001 - sin ultralytics/pesos/red
            if backend == "yolo":
                raise
            print(f"[aviso] YOLO no disponible ({exc}); "
                  f"se usará el backend clásico (sustracción de fondo).")
    return RastreadorClasico()
