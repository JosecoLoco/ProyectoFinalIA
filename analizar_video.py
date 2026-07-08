#!/usr/bin/env python3
"""CLI del detector de accidentes.

Uso:
    python analizar_video.py video.mp4          # analiza un solo video
    python analizar_video.py                    # analiza todo videos_entrada/
    python analizar_video.py --modelo yolov8s.pt --confianza 0.35 video.mp4

Los resultados (video anotado + reporte JSON) se guardan en resultados/.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

CARPETA_ENTRADA = Path("videos_entrada")
CARPETA_SALIDA = Path("resultados")
EXTENSIONES = {".mp4", ".avi", ".mov", ".mkv"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Detector de accidentes de tránsito en video")
    parser.add_argument("videos", nargs="*", help="Rutas de videos a analizar "
                        "(si se omite, se analiza toda la carpeta videos_entrada/)")
    parser.add_argument("--backend", default="auto",
                        choices=["auto", "yolo", "clasico"],
                        help="Detector a usar: yolo (YOLOv8+ByteTrack), clasico "
                             "(sustracción de fondo, sin descargas) o auto")
    parser.add_argument("--modelo", default="yolov8n.pt",
                        help="Pesos YOLOv8 a usar (por defecto yolov8n.pt)")
    parser.add_argument("--confianza", type=float, default=0.30,
                        help="Confianza mínima de detección (por defecto 0.30)")
    parser.add_argument("--salida", default=str(CARPETA_SALIDA),
                        help="Carpeta de salida (por defecto resultados/)")
    args = parser.parse_args()

    if args.videos:
        rutas = [Path(v) for v in args.videos]
    else:
        rutas = sorted(p for p in CARPETA_ENTRADA.glob("*")
                       if p.suffix.lower() in EXTENSIONES)
        if not rutas:
            print(f"No hay videos en {CARPETA_ENTRADA}/. "
                  f"Copia un .mp4 ahí o pasa la ruta como argumento.")
            return 1

    faltantes = [r for r in rutas if not r.exists()]
    if faltantes:
        print(f"No se encontraron: {', '.join(map(str, faltantes))}")
        return 1

    from src.pipeline import DetectorAccidentes  # importación tardía (carga YOLO)

    detector = DetectorAccidentes(backend=args.backend, modelo=args.modelo,
                                  confianza=args.confianza)
    for ruta in rutas:
        print(f"\n=== Analizando {ruta} ===")

        def progreso(actual, total):
            if actual % 50 == 0 or actual == total:
                print(f"  frame {actual}/{total} ({100 * actual / total:.0f}%)", flush=True)

        resumen = detector.analizar(ruta, carpeta_salida=args.salida, progreso=progreso)
        print(f"\nResumen de {ruta.name}: {resumen['choques']} choque(s), "
              f"{resumen['casi_choques']} casi-choque(s) "
              f"en {resumen['duracion_seg']} s de video.")
        print(f"  Video anotado: {resumen['video_anotado']}")
        print(f"  Reporte JSON:  {resumen['reporte']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
