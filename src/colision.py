"""Lógica de detección de choques y casi-choques a partir de trayectorias.

Este módulo NO depende de YOLO ni de OpenCV: recibe por cada frame la lista
de vehículos rastreados (id + caja delimitadora) y decide si ocurrió:

  * CHOQUE      -> dos vehículos que se aproximaban entran en contacto
                   (solapamiento de cajas) y al menos uno sufre un cambio
                   brusco de velocidad (el "impacto").
  * CASI_CHOQUE -> dos vehículos llegan a estar muy cerca con un tiempo a
                   colisión (TTC) bajo, pero logran separarse sin contacto.

Todas las distancias/velocidades se normalizan por la diagonal media de las
cajas de los dos vehículos involucrados ("unidades"), de modo que los
umbrales sean independientes de la resolución del video y de la distancia
de la cámara. 1 unidad ~ el tamaño de un vehículo en pantalla.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass, field


Caja = tuple[float, float, float, float]  # x1, y1, x2, y2


@dataclass
class Evento:
    """Un evento de alerta detectado en el video."""

    tipo: str            # "choque" o "casi_choque"
    frame: int           # frame en el que se confirma el evento
    tiempo_seg: float    # instante del video en segundos
    ids: tuple[int, int]  # ids de los dos vehículos involucrados
    puntuacion: float    # confianza heurística [0, 1]
    detalle: str = ""

    def como_dict(self) -> dict:
        return {
            "tipo": self.tipo,
            "frame": self.frame,
            "tiempo_seg": round(self.tiempo_seg, 2),
            "vehiculos": list(self.ids),
            "puntuacion": round(self.puntuacion, 3),
            "detalle": self.detalle,
        }


@dataclass
class _EstadoPar:
    """Estado interno del análisis de un par de vehículos."""

    historia: deque = field(default_factory=lambda: deque(maxlen=60))
    casi_pendiente: dict | None = None      # candidato a casi-choque
    ultimo_evento: dict = field(default_factory=dict)  # tipo -> frame
    estuvieron_separados: bool = False      # el par se observó alguna vez lejos


def iou(a: Caja, b: Caja) -> float:
    """Intersección sobre unión de dos cajas."""
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0:
        return 0.0
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return inter / (area_a + area_b - inter)


def distancia_bordes(a: Caja, b: Caja) -> float:
    """Distancia mínima en píxeles entre los bordes de dos cajas (0 si se tocan)."""
    dx = max(0.0, max(a[0], b[0]) - min(a[2], b[2]))
    dy = max(0.0, max(a[1], b[1]) - min(a[3], b[3]))
    return math.hypot(dx, dy)


class AnalizadorColisiones:
    """Analiza trayectorias frame a frame y emite eventos de choque/casi-choque.

    Parámetros (todos los umbrales en "unidades" = diagonal media del par):
        fps:              cuadros por segundo del video.
        umbral_iou:       solapamiento mínimo para considerar contacto físico.
        umbral_impacto:   cambio de velocidad (unid/s) que se considera impacto.
        vel_aprox_min:    velocidad de aproximación mínima (unid/s) para que el
                          contacto cuente como choque (evita autos estacionados).
        dist_casi:        separación máxima entre bordes (unid) para casi-choque.
        ttc_max_seg:      tiempo a colisión máximo (s) para casi-choque.
        enfriamiento_seg: tiempo mínimo entre alertas repetidas del mismo par.
        ventana:          nº de frames usados para estimar velocidades.
    """

    def __init__(
        self,
        fps: float,
        umbral_iou: float = 0.06,
        umbral_impacto: float = 1.4,
        vel_aprox_min: float = 0.45,
        dist_casi: float = 0.2,
        ttc_max_seg: float = 1.2,
        enfriamiento_seg: float = 4.0,
        ventana: int = 5,
    ) -> None:
        if fps <= 0:
            raise ValueError("fps debe ser positivo")
        self.fps = fps
        self.umbral_iou = umbral_iou
        self.umbral_impacto = umbral_impacto
        self.vel_aprox_min = vel_aprox_min
        self.dist_casi = dist_casi
        self.ttc_max_seg = ttc_max_seg
        self.enfriamiento = int(enfriamiento_seg * fps)
        self.ventana = ventana

        # id -> deque de (frame, cx, cy, diag)
        self._pistas: dict[int, deque] = defaultdict(lambda: deque(maxlen=90))
        self._cajas: dict[int, Caja] = {}
        self._pares: dict[tuple[int, int], _EstadoPar] = defaultdict(_EstadoPar)
        self.eventos: list[Evento] = []

    # ------------------------------------------------------------------ #
    #  Utilidades sobre pistas individuales
    # ------------------------------------------------------------------ #
    def _velocidad(self, vid: int, retraso: int = 0) -> tuple[float, float] | None:
        """Velocidad (px/frame) estimada sobre la ventana, `retraso` frames atrás."""
        pista = self._pistas[vid]
        n = len(pista)
        i_fin = n - 1 - retraso
        i_ini = i_fin - self.ventana
        if i_ini < 0:
            return None
        f0, x0, y0, _ = pista[i_ini]
        f1, x1, y1, _ = pista[i_fin]
        df = f1 - f0
        if df <= 0:
            return None
        return (x1 - x0) / df, (y1 - y0) / df

    def _cambio_velocidad(self, vid: int) -> float | None:
        """Magnitud del cambio del vector velocidad (px/frame) entre el inicio
        y el final de la ventana más reciente. Un valor alto = impacto/frenazo."""
        v_ahora = self._velocidad(vid)
        v_antes = self._velocidad(vid, retraso=self.ventana)
        if v_ahora is None or v_antes is None:
            return None
        return math.hypot(v_ahora[0] - v_antes[0], v_ahora[1] - v_antes[1])

    # ------------------------------------------------------------------ #
    #  Actualización principal
    # ------------------------------------------------------------------ #
    def update(self, frame: int, detecciones: list[tuple[int, Caja]]) -> list[Evento]:
        """Procesa un frame y devuelve los eventos confirmados en él."""
        self._cajas = {}
        for vid, caja in detecciones:
            x1, y1, x2, y2 = caja
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            diag = math.hypot(x2 - x1, y2 - y1)
            self._pistas[vid].append((frame, cx, cy, diag))
            self._cajas[vid] = caja

        nuevos: list[Evento] = []
        ids = sorted(self._cajas)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                ev = self._analizar_par(frame, a, b)
                if ev:
                    nuevos.append(ev)

        # Los casi-choques pendientes de pares que ya no se ven juntos también
        # deben confirmarse (p. ej. un vehículo salió de escena).
        nuevos.extend(self._confirmar_pendientes(frame))

        self.eventos.extend(nuevos)
        return nuevos

    def finalizar(self) -> list[Evento]:
        """Confirma los casi-choques que quedaron pendientes al terminar el video."""
        nuevos = self._confirmar_pendientes(frame=None, forzar=True)
        self.eventos.extend(nuevos)
        return nuevos

    # ------------------------------------------------------------------ #
    #  Análisis por par
    # ------------------------------------------------------------------ #
    def _analizar_par(self, frame: int, a: int, b: int) -> Evento | None:
        caja_a, caja_b = self._cajas[a], self._cajas[b]
        pista_a, pista_b = self._pistas[a], self._pistas[b]
        if len(pista_a) <= self.ventana or len(pista_b) <= self.ventana:
            return None

        diag_a, diag_b = pista_a[-1][3], pista_b[-1][3]
        unidad = (diag_a + diag_b) / 2.0
        if unidad <= 1e-6:
            return None

        # Distancias y cinemática normalizadas
        solape = iou(caja_a, caja_b)
        sep_u = distancia_bordes(caja_a, caja_b) / unidad

        va, vb = self._velocidad(a), self._velocidad(b)
        if va is None or vb is None:
            return None
        cxa, cya = pista_a[-1][1], pista_a[-1][2]
        cxb, cyb = pista_b[-1][1], pista_b[-1][2]
        dx, dy = cxb - cxa, cyb - cya
        dist_c = math.hypot(dx, dy)
        if dist_c < 1e-6:
            aprox_u = 0.0
        else:
            # Velocidad de aproximación: cuánto se reduce la distancia por seg.
            vrelx, vrely = va[0] - vb[0], va[1] - vb[1]
            aprox_u = (vrelx * dx + vrely * dy) / dist_c * self.fps / unidad

        estado = self._pares[(a, b)]
        estado.historia.append((frame, solape, sep_u, aprox_u))
        if sep_u > 0.8:
            estado.estuvieron_separados = True
        # Solo se analizan pares que alguna vez se observaron separados: dos
        # "pistas" que nacen pegadas suelen ser fragmentos del mismo vehículo
        # (ruido de segmentación), no dos vehículos a punto de chocar.
        if not estado.estuvieron_separados:
            return None

        # --- 1) CHOQUE: contacto + aproximación previa + impacto ------------
        # Hay "contacto" si las cajas se solapan o sus bordes llegan a tocarse
        # (un impacto lateral rasante puede dar IoU ~ 0).
        contacto = solape >= self.umbral_iou or sep_u <= 0.05
        if contacto:
            ev = self._evaluar_choque(frame, a, b, estado, solape, unidad)
            if ev:
                return ev

        # --- 2) CASI-CHOQUE: cerca, rápido y con TTC bajo -------------------
        if not contacto and aprox_u >= self.vel_aprox_min:
            ttc = sep_u / aprox_u if aprox_u > 1e-6 else math.inf
            if sep_u <= self.dist_casi and ttc <= self.ttc_max_seg:
                pend = estado.casi_pendiente
                if pend is None or sep_u < pend["sep_u"]:
                    estado.casi_pendiente = {
                        "frame": frame,
                        "sep_u": sep_u,
                        "ttc": ttc,
                        "ids": (a, b),
                    }

        # --- 3) El par se separó: confirmar casi-choque pendiente -----------
        if estado.casi_pendiente and sep_u > max(2.5 * self.dist_casi, 1.0):
            return self._emitir_casi(frame, estado)

        return None

    def _evaluar_choque(
        self, frame: int, a: int, b: int, estado: _EstadoPar,
        solape: float, unidad: float,
    ) -> Evento | None:
        if not self._permitido(estado, "choque", frame):
            return None

        # ¿Se estaban aproximando poco antes del contacto?
        aprox_previa = 0.0
        for f, _s, _d, aprox in estado.historia:
            if frame - int(2.0 * self.fps) <= f < frame:
                aprox_previa = max(aprox_previa, aprox)
        if aprox_previa < self.vel_aprox_min:
            return None  # p. ej. autos en fila detenidos con cajas solapadas

        # ¿Hubo un cambio brusco de velocidad (impacto) en alguno de los dos?
        impactos = []
        for vid in (a, b):
            dv = self._cambio_velocidad(vid)
            if dv is not None:
                impactos.append(dv * self.fps / unidad)  # unid/s
        if not impactos or max(impactos) < self.umbral_impacto:
            return None

        estado.ultimo_evento["choque"] = frame
        estado.casi_pendiente = None  # el contacto anula el casi-choque
        puntuacion = min(1.0, 0.5 + solape + max(impactos) / (4 * self.umbral_impacto))
        return Evento(
            tipo="choque",
            frame=frame,
            tiempo_seg=frame / self.fps,
            ids=(a, b),
            puntuacion=puntuacion,
            detalle=(
                f"IoU={solape:.2f}, aprox. previa={aprox_previa:.2f} unid/s, "
                f"impacto={max(impactos):.2f} unid/s"
            ),
        )

    def _emitir_casi(self, frame: int, estado: _EstadoPar) -> Evento | None:
        pend = estado.casi_pendiente
        estado.casi_pendiente = None
        if pend is None or not self._permitido(estado, "casi_choque", pend["frame"]):
            return None
        estado.ultimo_evento["casi_choque"] = pend["frame"]
        puntuacion = min(1.0, 0.4 + (self.ttc_max_seg - min(pend["ttc"], self.ttc_max_seg))
                         / self.ttc_max_seg * 0.6)
        return Evento(
            tipo="casi_choque",
            frame=pend["frame"],
            tiempo_seg=pend["frame"] / self.fps,
            ids=pend["ids"],
            puntuacion=puntuacion,
            detalle=f"separación mínima={pend['sep_u']:.2f} unid, TTC={pend['ttc']:.2f} s",
        )

    def _confirmar_pendientes(self, frame: int | None, forzar: bool = False) -> list[Evento]:
        """Confirma casi-choques cuyos pares dejaron de coincidir en pantalla."""
        confirmados = []
        for (a, b), estado in self._pares.items():
            pend = estado.casi_pendiente
            if not pend:
                continue
            desaparecido = a not in self._cajas or b not in self._cajas
            expirado = frame is not None and frame - pend["frame"] > int(2.0 * self.fps)
            if forzar or (desaparecido and expirado):
                ev = self._emitir_casi(frame if frame is not None else pend["frame"], estado)
                if ev:
                    confirmados.append(ev)
        return confirmados

    def _permitido(self, estado: _EstadoPar, tipo: str, frame: int) -> bool:
        ultimo = estado.ultimo_evento.get(tipo)
        if tipo == "casi_choque" and "choque" in estado.ultimo_evento:
            # Un par que ya chocó no genera además alertas de casi-choque.
            return False
        return ultimo is None or frame - ultimo >= self.enfriamiento
