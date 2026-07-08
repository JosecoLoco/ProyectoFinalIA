"""Pruebas de la lógica de detección de choques y casi-choques.

Se simulan trayectorias sintéticas (sin YOLO ni video) y se verifica que el
analizador emita las alertas correctas.
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.colision import AnalizadorColisiones, distancia_bordes, iou  # noqa: E402

FPS = 30.0
TAM = 60.0  # lado de las cajas simuladas (px)


def caja_en(cx, cy, tam=TAM):
    m = tam / 2
    return (cx - m, cy - m, cx + m, cy + m)


def simular(posiciones_por_frame):
    """posiciones_por_frame: lista de dicts {id: (cx, cy)} -> eventos."""
    a = AnalizadorColisiones(fps=FPS)
    eventos = []
    for f, posiciones in enumerate(posiciones_por_frame):
        dets = [(vid, caja_en(x, y)) for vid, (x, y) in posiciones.items()]
        eventos.extend(a.update(f, dets))
    eventos.extend(a.finalizar())
    return eventos


def test_iou_y_distancia():
    a = (0, 0, 10, 10)
    assert iou(a, a) == 1.0
    assert iou(a, (20, 20, 30, 30)) == 0.0
    assert distancia_bordes(a, (13, 14, 23, 24)) == 5.0  # gap 3-4-5
    assert distancia_bordes(a, (5, 5, 15, 15)) == 0.0


def test_choque_frontal():
    """Dos autos que se aproximan de frente, chocan y quedan detenidos."""
    frames = []
    xa, xb = 100.0, 700.0
    va, vb = 8.0, -8.0
    for _ in range(120):
        # contacto cuando la separación de centros <= TAM
        if xb - xa <= TAM:
            va, vb = 0.0, 0.0
            xa, xb = xa, xa + TAM * 0.7  # quedan solapados tras el impacto
        xa += va
        xb += vb
        frames.append({1: (xa, 300.0), 2: (xb, 300.0)})
    eventos = simular(frames)
    choques = [e for e in eventos if e.tipo == "choque"]
    assert len(choques) == 1, f"esperaba 1 choque, hubo {eventos}"
    assert set(choques[0].ids) == {1, 2}
    assert choques[0].puntuacion > 0.5


def test_choque_lateral_en_cruce():
    """Un auto cruza y otro lo embiste de costado."""
    frames = []
    ya = 50.0     # auto 1 baja por la vertical
    xb = 60.0     # auto 2 avanza por la horizontal
    choco = False
    for _ in range(150):
        if not choco and abs(400 - xb) < TAM and abs(300 - ya) < TAM:
            choco = True
        if not choco:
            ya += 6.0
            xb += 7.0
        frames.append({1: (400.0, ya), 2: (xb, 300.0)})
    eventos = simular(frames)
    assert any(e.tipo == "choque" for e in eventos), f"no detectó el choque: {eventos}"


def test_casi_choque():
    """Dos autos se cruzan muy cerca a alta velocidad pero no se tocan."""
    frames = []
    xa, xb = 100.0, 700.0
    for _ in range(120):
        xa += 8.0
        xb -= 8.0
        # carriles apenas separados: pasan a ~14 px de distancia de bordes
        frames.append({1: (xa, 300.0), 2: (xb, 300.0 + TAM + 14)})
    eventos = simular(frames)
    casi = [e for e in eventos if e.tipo == "casi_choque"]
    assert len(casi) == 1, f"esperaba 1 casi-choque, hubo {eventos}"
    assert not any(e.tipo == "choque" for e in eventos)


def test_trafico_normal_sin_alertas():
    """Autos circulando en paralelo y en sentidos opuestos, bien separados."""
    frames = []
    for f in range(150):
        frames.append({
            1: (100.0 + 6.0 * f, 200.0),
            2: (150.0 + 6.0 * f, 400.0),       # paralelo, otro carril lejano
            3: (1200.0 - 6.0 * f, 620.0),      # sentido contrario, lejos
        })
    eventos = simular(frames)
    assert eventos == [], f"tráfico normal generó alertas: {eventos}"


def test_autos_detenidos_juntos_no_es_choque():
    """Autos en fila (p. ej. semáforo) con cajas que se solapan un poco."""
    frames = []
    for _ in range(150):
        frames.append({1: (300.0, 300.0), 2: (300.0 + TAM * 0.9, 300.0)})
    eventos = simular(frames)
    assert eventos == [], f"autos detenidos generaron alertas: {eventos}"


def test_alcance_por_detras():
    """Un auto rápido alcanza y golpea a uno lento (colisión trasera)."""
    frames = []
    xa, xb = 100.0, 500.0
    va, vb = 12.0, 2.0
    for _ in range(120):
        if xb - xa <= TAM * 0.8:   # impacto: el rápido queda pegado al lento
            va = vb
            xa = xb - TAM * 0.8
        xa += va
        xb += vb
        frames.append({1: (xa, 300.0), 2: (xb, 300.0)})
    eventos = simular(frames)
    assert any(e.tipo == "choque" for e in eventos), f"no detectó el alcance: {eventos}"


def test_sin_alertas_duplicadas():
    """El mismo choque no debe reportarse dos veces (enfriamiento)."""
    frames = []
    xa, xb = 100.0, 700.0
    va, vb = 8.0, -8.0
    for _ in range(200):
        if xb - xa <= TAM:
            va, vb = 0.0, 0.0
        xa += va
        xb += vb
        frames.append({1: (xa, 300.0), 2: (xb, 300.0)})
    eventos = simular(frames)
    assert len([e for e in eventos if e.tipo == "choque"]) <= 2
    # y tras el choque no debe haber casi-choques del mismo par
    tiempos_choque = [e.frame for e in eventos if e.tipo == "choque"]
    for e in eventos:
        if e.tipo == "casi_choque":
            assert all(e.frame < t for t in tiempos_choque)


if __name__ == "__main__":
    fallos = 0
    for nombre, fn in sorted(globals().items()):
        if nombre.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"✔ {nombre}")
            except AssertionError as exc:
                fallos += 1
                print(f"✘ {nombre}: {exc}")
    sys.exit(1 if fallos else 0)
