#!/usr/bin/env python3
"""Descarga videos de prueba de tráfico vehicular a videos_entrada/.

Fuentes públicas y gratuitas para probar el sistema sin buscar videos propios.
Para evaluar choques reales se recomienda además el Car Crash Dataset (CCD):
https://github.com/Cogito2012/CarCrashDataset  (clips de accidentes de
cámaras de vigilancia y dashcams, con anotaciones).
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent / "videos_entrada"

VIDEOS = {
    # Tráfico vehicular en autopista (Roboflow Supervision, uso libre en demos)
    "trafico_autopista.mp4":
        "https://media.roboflow.com/supervision/video-examples/vehicles.mp4",
    # Intersección con tráfico cruzado
    "trafico_interseccion.mp4":
        "https://media.roboflow.com/supervision/video-examples/vehicles-2.mp4",
}


def main() -> int:
    CARPETA.mkdir(exist_ok=True)
    for nombre, url in VIDEOS.items():
        destino = CARPETA / nombre
        if destino.exists():
            print(f"✔ {nombre} ya existe, se omite")
            continue
        print(f"Descargando {nombre} ...")
        try:
            urllib.request.urlretrieve(url, destino)
            print(f"✔ {nombre} ({destino.stat().st_size / 1e6:.1f} MB)")
        except Exception as exc:  # noqa: BLE001
            print(f"✘ No se pudo descargar {url}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
