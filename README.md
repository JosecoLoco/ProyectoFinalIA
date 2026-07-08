# 🚗💥 Detección de Accidentes de Tránsito en Video de Vigilancia

Proyecto final de **Inteligencia Artificial 1** (Ingeniería de Software – UDLA).

Sistema que recibe un video de cámara de vigilancia (`.mp4`), identifica el
momento en que ocurre un **accidente de tránsito** y genera la **alerta**
correspondiente. Además detecta **casi-choques** (near-miss): situaciones en
las que dos vehículos estuvieron a punto de colisionar.

| Monitoreo | Casi-choque | Choque |
|---|---|---|
| ![Monitoreo](docs/capturas/monitoreo.png) | ![Casi-choque](docs/capturas/casi_choque.png) | ![Choque](docs/capturas/choque.png) |

## ¿Qué produce el sistema?

Para cada video analizado se genera en `resultados/`:

* **Video anotado** (`*_analizado.mp4`): cajas de cada vehículo con su ID y
  trayectoria, banner de alerta en el momento del evento y contador acumulado.
* **Reporte JSON** (`*_reporte.json`): lista de eventos con tipo
  (`choque` / `casi_choque`), instante (frame y segundos), vehículos
  involucrados y puntuación de confianza.
* **Alertas en consola** en el instante en que se detecta cada evento.

## Instalación

```bash
git clone https://github.com/JosecoLoco/ProyectoFinalIA.git
cd ProyectoFinalIA
python -m venv venv && source venv/bin/activate   # en Windows: venv\Scripts\activate
pip install -r requirements.txt
```

> La primera vez que se use el backend YOLO, `ultralytics` descargará
> automáticamente los pesos `yolov8n.pt` (~6 MB).

## Uso

### Opción 1 — Aplicación web (subir el MP4 desde el navegador)

```bash
python app.py
```

Abrir <http://localhost:5000>, seleccionar el archivo `.mp4` y presionar
**Analizar video**. La página muestra el progreso y, al terminar, el número de
choques/casi-choques con enlaces para descargar el video anotado y el reporte.

### Opción 2 — Carpeta de entrada + línea de comandos

Copiar los videos a la carpeta **`videos_entrada/`** y ejecutar:

```bash
python analizar_video.py                 # analiza todos los videos de videos_entrada/
python analizar_video.py mi_video.mp4    # o un video específico
```

Parámetros útiles:

```bash
python analizar_video.py --backend yolo      video.mp4   # YOLOv8 + ByteTrack (recomendado)
python analizar_video.py --backend clasico   video.mp4   # sin descargas ni GPU
python analizar_video.py --modelo yolov8s.pt video.mp4   # un modelo más preciso
```

### Demo sin videos reales

```bash
python scripts/generar_video_demo.py     # crea videos_entrada/demo_choque.mp4
python analizar_video.py --backend clasico videos_entrada/demo_choque.mp4
```

Salida esperada: **1 casi-choque (~t=9.5 s)** y **1 choque (~t=16 s)**.

También hay un script que descarga videos públicos de tráfico real:

```bash
python scripts/descargar_videos_prueba.py
```

## Arquitectura

```
video.mp4 ─▶ Detección + seguimiento ─▶ Análisis de colisiones ─▶ Salidas
             (src/deteccion.py)          (src/colision.py)         (src/pipeline.py)
             YOLOv8 + ByteTrack   o      trayectorias, TTC,        video anotado,
             MOG2 + rastreador IoU       solapamiento, impacto     reporte JSON, alertas
```

### 1. Detección y seguimiento (`src/deteccion.py`)

Dos backends intercambiables que entregan, por frame, la lista de vehículos
`(id, caja)`:

* **`yolo`** *(recomendado)*: YOLOv8 preentrenado en COCO detecta autos,
  motos, buses y camiones; ByteTrack mantiene la identidad de cada vehículo
  entre frames.
* **`clasico`**: sustracción de fondo MOG2 + análisis de contornos +
  rastreador propio por IoU. No necesita modelos ni internet y funciona bien
  con cámaras fijas. Maneja explícitamente la **fusión de blobs**: cuando dos
  vehículos se ven como un solo blob (típico en un choque), cada pista
  conserva su tamaño y avanza con su velocidad estimada confinada al blob,
  de modo que la frenada brusca del impacto sigue siendo observable.

### 2. Análisis de colisiones (`src/colision.py`)

Trabaja solo con trayectorias (independiente del detector). Todas las
magnitudes se normalizan por el tamaño de los vehículos en pantalla
(1 "unidad" ≈ la diagonal de un vehículo), lo que hace al sistema robusto a
la resolución y a la distancia de la cámara.

* **CHOQUE** — se emite cuando se cumplen las tres condiciones:
  1. *Contacto*: las cajas se solapan (IoU) o sus bordes se tocan.
  2. *Aproximación previa*: en los 2 s anteriores los vehículos se acercaban
     a velocidad significativa (descarta autos detenidos en fila).
  3. *Impacto*: al menos uno sufre un cambio brusco de velocidad
     (desaceleración/desvío repentino).
* **CASI-CHOQUE** — dos vehículos llegan a estar muy cerca
  (separación < 0.2 unidades) con un **tiempo a colisión (TTC)** < 1.2 s,
  pero logran separarse sin contacto. La alerta se confirma en el momento de
  máxima cercanía, una vez que el par se separa.
* Un mecanismo de *enfriamiento* evita alertas duplicadas del mismo par y un
  par que ya chocó no genera además casi-choques.

## Estructura del repositorio

```
├── app.py                     # aplicación web (subida de MP4 + resultados)
├── analizar_video.py          # interfaz de línea de comandos
├── videos_entrada/            # ⬅ carpeta donde se suben/copian los videos
├── resultados/                # videos anotados + reportes JSON
├── src/
│   ├── deteccion.py           # backends de detección + seguimiento
│   ├── colision.py            # lógica de choques y casi-choques
│   └── pipeline.py            # orquestación, anotación y reportes
├── scripts/
│   ├── generar_video_demo.py  # video sintético de demostración
│   └── descargar_videos_prueba.py
├── tests/                     # pruebas unitarias (sin YOLO ni video)
└── templates/index.html       # interfaz web
```

## Pruebas

```bash
python tests/test_colision.py    # 8 pruebas: choque frontal/lateral/alcance,
python tests/test_deteccion.py   #   casi-choque, tráfico normal, duplicados,
                                 #   fusión de blobs, estabilidad de ids
```

## Datasets recomendados para evaluación

* **CCD – Car Crash Dataset**: ~1 500 clips de accidentes + 3 000 normales
  (<https://github.com/Cogito2012/CarCrashDataset>).
* **CADP – Car Accident Detection and Prediction**: 1 416 segmentos de
  accidentes de cámaras CCTV (<https://ankitshah009.github.io/accident_forecasting_traffic_camera>).
* **DoTA – Detection of Traffic Anomaly**: 4 677 videos con anomalías
  (<https://github.com/MoonBlvd/Detection-of-Traffic-Anomaly>).

Para evaluar: colocar los clips en `videos_entrada/`, ejecutar
`python analizar_video.py` y contrastar los eventos del reporte JSON con las
anotaciones del dataset (precisión/recall y error temporal de la alerta).

## Limitaciones y mejoras futuras

* El backend clásico requiere cámara fija; con cámaras móviles usar YOLO.
* Oclusiones fuertes o vehículos muy lejanos pueden fragmentar las pistas.
* Mejoras propuestas: homografía para trabajar en coordenadas de piso reales,
  clasificador temporal (p. ej. transformer de video) sobre los candidatos
  detectados, notificaciones (correo/Telegram) al generarse una alerta y
  procesamiento de streams RTSP en tiempo real.
