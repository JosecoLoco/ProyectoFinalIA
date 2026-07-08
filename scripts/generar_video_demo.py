#!/usr/bin/env python3
"""Genera un video sintético de demostración en videos_entrada/demo_choque.mp4.

Simula una cámara de vigilancia sobre una intersección con tres escenas:

  1. Tráfico normal: vehículos circulando por sus carriles.
  2. CASI-CHOQUE:    dos vehículos se cruzan a alta velocidad casi tocándose.
  3. CHOQUE:         un vehículo embiste a otro en el cruce y ambos quedan
                     detenidos.

Sirve para probar el sistema completo sin necesidad de videos reales
(especialmente con el backend "clasico"). Con videos reales de vigilancia,
usar el backend "yolo".
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ANCHO, ALTO, FPS = 960, 540, 30.0
SALIDA = Path(__file__).resolve().parent.parent / "videos_entrada" / "demo_choque.mp4"


def dibujar_fondo() -> np.ndarray:
    """Intersección: dos vías que se cruzan sobre césped."""
    fondo = np.full((ALTO, ANCHO, 3), (60, 120, 60), np.uint8)   # césped
    cv2.rectangle(fondo, (0, 190), (ANCHO, 350), (90, 90, 90), -1)   # vía horizontal
    cv2.rectangle(fondo, (400, 0), (560, ALTO), (90, 90, 90), -1)    # vía vertical
    for x in range(0, ANCHO, 60):  # línea central discontinua
        if not 380 <= x <= 580:
            cv2.line(fondo, (x, 270), (x + 30, 270), (200, 200, 200), 3)
    for y in range(0, ALTO, 60):
        if not 170 <= y <= 370:
            cv2.line(fondo, (480, y), (480, y + 30), (200, 200, 200), 3)
    return fondo


def dibujar_auto(frame, cx, cy, color, horizontal=True, largo=88, ancho=44):
    """Vehículo estilizado (carrocería, cabina y ruedas) centrado en (cx, cy)."""
    cx, cy = int(cx), int(cy)
    l, a = (largo, ancho) if horizontal else (ancho, largo)
    x1, y1 = cx - l // 2, cy - a // 2
    cv2.rectangle(frame, (x1, y1), (x1 + l, y1 + a), color, -1)
    oscuro = tuple(int(c * 0.55) for c in color)
    if horizontal:
        cv2.rectangle(frame, (x1 + l // 4, y1 + 6), (x1 + 3 * l // 4, y1 + a - 6), oscuro, -1)
        for wx in (x1 + l // 5, x1 + 4 * l // 5):
            for wy in (y1 - 3, y1 + a - 3):
                cv2.circle(frame, (wx, wy), 6, (25, 25, 25), -1)
    else:
        cv2.rectangle(frame, (x1 + 6, y1 + l // 4), (x1 + a - 6, y1 + 3 * l // 4), oscuro, -1)
        for wy in (y1 + l // 5, y1 + 4 * l // 5):
            for wx in (x1 - 3, x1 + a - 3):
                cv2.circle(frame, (wx, wy), 6, (25, 25, 25), -1)


def main() -> int:
    SALIDA.parent.mkdir(exist_ok=True)
    escritor = cv2.VideoWriter(str(SALIDA), cv2.VideoWriter_fourcc(*"mp4v"),
                               FPS, (ANCHO, ALTO))
    fondo = dibujar_fondo()
    total = int(24 * FPS)  # 24 segundos

    # Estado de la escena de choque (t >= 14 s)
    xc, yc = -120.0, 232.0      # auto embistiente (horizontal, carril superior)
    yv = -140.0                  # auto embestido (vertical, cruza el cruce)
    choco = False

    for f in range(total):
        t = f / FPS
        frame = fondo.copy()

        # --- Escena 1 (0-13.5 s): tráfico normal de fondo ------------------
        # (se despeja antes de la escena del choque para no interferir)
        if t < 13.5:
            x1 = (t * 150) % (ANCHO + 240) - 120          # carril inferior, a la derecha
            dibujar_auto(frame, x1, 315, (200, 160, 60))
        if t < 8:
            x2 = ANCHO + 120 - (t * 130) % (ANCHO + 240)  # carril superior, a la izquierda
            dibujar_auto(frame, x2, 232, (80, 80, 210))

        # --- Escena 2 (8-13 s): CASI-CHOQUE en el cruce --------------------
        if 8 <= t <= 13:
            tt = t - 8
            xa = -120 + tt * 320                       # rápido hacia la derecha
            ya_ = ALTO + 140 - tt * 240                # rápido hacia arriba
            dibujar_auto(frame, xa, 262, (60, 200, 220))
            dibujar_auto(frame, 452, ya_, (180, 90, 200), horizontal=False)

        # --- Escena 3 (14 s en adelante): CHOQUE ---------------------------
        if t >= 14:
            tt = t - 14
            if not choco:
                xc = -120 + tt * 300
                yv = -140 + tt * 190
                # ¿colisión? (el embistiente alcanza al que cruza)
                if abs(xc - 480) < 60 and abs(yv - 232) < 55:
                    choco = True
            if choco:  # quedan detenidos y ligeramente girados
                dibujar_auto(frame, xc, yc, (50, 60, 230))
                dibujar_auto(frame, 480, yv, (230, 200, 40), horizontal=False)
                # "humo" del impacto
                for k in range(5):
                    cv2.circle(frame, (int(xc) + 40 + 8 * k, 210 - 6 * k),
                               10 + 2 * k, (210, 210, 210), -1)
            else:
                dibujar_auto(frame, xc, yc, (50, 60, 230))
                dibujar_auto(frame, 480, yv, (230, 200, 40), horizontal=False)

        escritor.write(frame)

    escritor.release()
    print(f"✔ Video de demostración generado: {SALIDA} "
          f"({SALIDA.stat().st_size / 1e6:.1f} MB, {total / FPS:.0f} s)")
    print("Esperado: 1 casi-choque (~t=10s) y 1 choque (~t=16s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
