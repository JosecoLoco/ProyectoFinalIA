"""Pruebas del rastreador IoU, incluido el manejo de fusiones de blobs."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.deteccion import _RastreadorIoU  # noqa: E402


def caja(cx, cy, tam=60):
    m = tam / 2
    return (cx - m, cy - m, cx + m, cy + m)


def test_ids_estables_en_movimiento():
    r = _RastreadorIoU()
    ids_vistos = set()
    for f in range(30):
        salida = dict(r.update([caja(100 + 5 * f, 200), caja(500 - 5 * f, 400)]))
        ids_vistos.update(salida)
        assert len(salida) == 2
    assert len(ids_vistos) == 2, f"los ids cambiaron: {ids_vistos}"


def test_fusion_mantiene_ambas_pistas():
    """Cuando dos vehículos quedan tan cerca que se detectan como un solo
    blob, ambas pistas deben seguir existiendo dentro del blob fusionado."""
    r = _RastreadorIoU()
    # Dos vehículos aproximándose
    for f in range(20):
        salida = dict(r.update([caja(100 + 10 * f, 300), caja(600 - 10 * f, 300)]))
    assert len(salida) == 2
    ids = sorted(salida)

    # Se fusionan en un solo blob grande durante varios frames
    for _ in range(10):
        salida = dict(r.update([(270, 270, 430, 330)]))
        assert sorted(salida) == ids, f"se perdió una pista en la fusión: {salida}"
        for c in salida.values():
            # Las sub-cajas deben quedar dentro del blob fusionado
            assert c[0] >= 269 and c[2] <= 431 and c[1] >= 269 and c[3] <= 331


def test_pista_perdida_se_elimina():
    r = _RastreadorIoU(max_perdidos=3)
    for f in range(10):
        r.update([caja(100 + 5 * f, 200)])
    for _ in range(5):  # el vehículo desaparece
        salida = r.update([])
    assert salida == []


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
