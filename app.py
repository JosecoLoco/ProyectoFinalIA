#!/usr/bin/env python3
"""Aplicación web para subir videos MP4 y detectar accidentes de tránsito.

Ejecutar con:
    python app.py
y abrir http://localhost:5000 en el navegador.

Los videos subidos se guardan en videos_entrada/ y los resultados
(video anotado + reporte JSON) en resultados/.
"""

from __future__ import annotations

import threading
import uuid
from pathlib import Path

from flask import (Flask, jsonify, redirect, render_template, request,
                   send_from_directory, url_for)
from werkzeug.utils import secure_filename

CARPETA_ENTRADA = Path("videos_entrada")
CARPETA_SALIDA = Path("resultados")
EXTENSIONES = {".mp4", ".avi", ".mov", ".mkv"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500 MB

# Estado de los trabajos de análisis: id -> dict
trabajos: dict[str, dict] = {}
_detector = None
_candado = threading.Lock()


def obtener_detector():
    """Carga YOLO una sola vez (es costoso)."""
    global _detector
    with _candado:
        if _detector is None:
            from src.pipeline import DetectorAccidentes
            _detector = DetectorAccidentes()
        return _detector


def analizar_en_fondo(trabajo_id: str, ruta_video: Path) -> None:
    trabajo = trabajos[trabajo_id]
    try:
        detector = obtener_detector()

        def progreso(actual, total):
            trabajo["progreso"] = round(100 * actual / total, 1)

        trabajo["estado"] = "procesando"
        resumen = detector.analizar(ruta_video, carpeta_salida=CARPETA_SALIDA,
                                    progreso=progreso)
        trabajo["estado"] = "completado"
        trabajo["progreso"] = 100.0
        trabajo["resumen"] = resumen
    except Exception as exc:  # noqa: BLE001 - se reporta al usuario
        trabajo["estado"] = "error"
        trabajo["error"] = str(exc)


@app.route("/")
def inicio():
    return render_template("index.html", trabajos=trabajos)


@app.route("/subir", methods=["POST"])
def subir():
    archivo = request.files.get("video")
    if not archivo or not archivo.filename:
        return redirect(url_for("inicio"))
    nombre = secure_filename(archivo.filename)
    if Path(nombre).suffix.lower() not in EXTENSIONES:
        return "Formato no soportado. Sube un archivo .mp4, .avi, .mov o .mkv", 400

    CARPETA_ENTRADA.mkdir(exist_ok=True)
    ruta = CARPETA_ENTRADA / nombre
    archivo.save(ruta)

    trabajo_id = uuid.uuid4().hex[:8]
    trabajos[trabajo_id] = {"video": nombre, "estado": "en_cola", "progreso": 0.0}
    threading.Thread(target=analizar_en_fondo, args=(trabajo_id, ruta),
                     daemon=True).start()
    return redirect(url_for("inicio"))


@app.route("/estado")
def estado():
    return jsonify(trabajos)


@app.route("/resultados/<path:nombre>")
def descargar_resultado(nombre: str):
    return send_from_directory(CARPETA_SALIDA.resolve(), nombre)


if __name__ == "__main__":
    CARPETA_ENTRADA.mkdir(exist_ok=True)
    CARPETA_SALIDA.mkdir(exist_ok=True)
    app.run(host="0.0.0.0", port=5000, debug=False)
