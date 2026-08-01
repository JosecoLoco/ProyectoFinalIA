# Portafolio — Paula Guerrero Benavides

Portafolio web con estética editorial de archivo: carpetas físicas, papeles superpuestos,
polaroids, postales, cintas adhesivas, etiquetas y notas manuscritas. Hecho **solo con HTML
y CSS**, sin JavaScript y sin dependencias externas (ni fuentes ni librerías por CDN), así
que funciona abriendo `index.html` directamente en el navegador.

## Estructura

```
index.html                  Portada, manifiesto, skills y las tres carpetas del archivo
proyectos/
  fragmentos-cotidianos.html       Colección 01 (incluye la sección de cianotipia)
  marea-dual.html                  Colección 02
  re-evolucion.html                Colección 03 (incluye componentes impresos en 3D)
  styling-cordillera-textil.html   Styling 01
  styling-ruido-blanco.html        Styling 02
  styling-casa-abierta.html        Styling 03
  3d-modelado-renders.html         3D · categoría A
  3d-impresion.html                3D · categoría B
assets/
  css/estilos.css           Hoja de estilo única, comentada por secciones
  img/*.svg                 106 imágenes de sustitución (ver más abajo)
```

## Cómo navega

1. **Portada**: identidad, nombre, oficios, texto «Soy Paula Guerrero Benavides» y las
   habilidades en fichas.
2. **El archivo**: al bajar aparecen tres carpetas — Colecciones, Styling y 3D.
   - Al pasar el cursor, la carpeta se levanta, crece un poco, gana sombra y asoman los
     papeles que guarda dentro.
   - Al hacer clic, la carpeta se abre y muestra sus subcarpetas.
3. **Subcarpetas**: cada una lleva nombre, dato (año o cliente) y fotografía de portada,
   y abre su propia página.
4. **Páginas de proyecto**: todas siguen la misma estructura (portada, concepto, moodboard,
   proceso o bocetos, resultado final) y terminan con enlaces al proyecto anterior y al
   siguiente, para que el recorrido sea continuo.

Las carpetas usan `<details>`/`<summary>` nativos: funcionan con teclado (Tab + Enter) y sin
JavaScript. La carpeta *Colecciones* viene abierta de inicio; para que empiece cerrada, quita
el atributo `open` de `<details class="carpeta" id="colecciones" open>` en `index.html`.

## Cómo reemplazar las fotografías

Todas las imágenes de `assets/img/` son **marcadores de posición** generados en SVG con la
paleta azul/celeste del sitio. Para poner las fotos reales hay dos caminos:

- **Lo más rápido**: guarda tu foto con el mismo nombre del archivo que quieres sustituir
  (por ejemplo `fragmentos-look-01.svg` → `fragmentos-look-01.jpg`) y actualiza esa extensión
  en el HTML donde aparezca.
- **Lo más ordenado**: pon tus fotos en `assets/img/` con los nombres que prefieras y cambia
  el `src` de cada `<img>`. Acuérdate de actualizar también el texto `alt`, que es lo que leen
  los lectores de pantalla y los buscadores.

Los nombres siguen un patrón fácil de rastrear: `colección-sección-número.svg`
(`marea-mood-02.svg`, `styling-01-final-03.svg`, `3d-pieza-04.svg`).

Las miniaturas de las subcarpetas se recortan a 4:3; las portadas de proyecto conservan la
proporción original de la foto, así que puedes usar vertical u horizontal según convenga.

## Qué texto conviene revisar

El contenido de la portada y de *Fragmentos Cotidianos*, *Marea Dual* y *Re Evolución* está
escrito a partir de la información entregada. En cambio, **los tres proyectos de styling
(Cordillera Textil, Ruido Blanco, Casa Abierta) y sus clientes son ejemplos** para mostrar la
estructura: reemplázalos por los proyectos y marcas reales. Lo mismo vale para el correo y
las redes del pie de página.

## Paleta y tipografía

Todo está centralizado en variables CSS al inicio de `assets/css/estilos.css`:

| Variable | Uso |
| --- | --- |
| `--papel`, `--papel-hueso` | fondos de papel |
| `--celeste-01` … `--celeste-04` | celestes de carpetas y etiquetas |
| `--azul`, `--azul-hondo`, `--azul-noche` | azules de tinta y títulos |
| `--ocre`, `--sello` | acentos cálidos, usados con moderación |
| `--display`, `--serif`, `--sans`, `--mono`, `--mano` | familias tipográficas |

Las tipografías son pilas del sistema (serif tipo Didot para titulares, monoespaciada para
etiquetas de archivo y una cursiva para las notas manuscritas), de modo que el sitio no
depende de descargas externas. Si más adelante quieres tipografías propias, basta con cambiar
esas cinco variables.

## Animaciones

Son deliberadamente discretas: las carpetas se levantan y se abren, las fotografías aparecen
con un desplazamiento suave al entrar en pantalla, y los elementos se mueven apenas al pasar
el cursor. El aparecer al hacer scroll usa `animation-timeline: view()`; en los navegadores
que aún no lo soportan el contenido simplemente se ve fijo, sin animación y sin ningún efecto
secundario. Todo el movimiento se desactiva si el sistema operativo tiene activada la
preferencia «reducir movimiento».
