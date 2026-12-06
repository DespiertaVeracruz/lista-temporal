"""
Robot de TV Azteca: recorre los canales de la guia, entra a cada uno,
deja que el reproductor pida su enlace temporal y arma lista-temporal.m3u8.
Si un canal falla en una corrida, se conserva su enlace anterior.
"""
import re
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

URL_PAGINA = "https://envivo.tvazteca.com/epg"
ARCHIVO_LISTA = "lista-temporal.m3u8"
ARCHIVO_DEBUG = "debug.txt"
ARCHIVO_FOTO = "pantalla.png"
ESPERA_MAX_SEG = 30
GRUPO = "TV Azteca"

# Nombres que NO son canales (logos del encabezado).
EXCLUIR = {"TV Azteca En Vivo"}

# Canales con direccion directa: (nombre, numero que sale en /watch/live/<numero>)
CANALES_DIRECTOS = [
    ("Azteca 7", "67da2962c4eed1a805b30e61"),
]
URL_DIRECTA = "https://envivo.tvazteca.com/watch/live/%s"

SELECTORES_PLAY = [
    'button[aria-label*="eproducir" i]',
    'button[aria-label*="play" i]',
    '[class*="play" i]',
    "video",
]

JS_LOGOS = """() => Array.from(document.querySelectorAll('button img'))
  .map(i => [i.alt || '', i.src || ''])"""

JS_ESTRUCTURA = """() => {
  const out = [];
  document.querySelectorAll('img').forEach(i => {
    const fila = i.closest('a,button,[role=button],[onclick],li,div');
    out.push([
      i.alt || '',
      (i.src || '').split('?')[0],
      fila ? fila.tagName + ' ' + (fila.className || '').toString().slice(0, 60) : '',
      fila ? (fila.innerText || '').replace(/\\s+/g, ' ').slice(0, 80) : ''
    ]);
  });
  return out;
}"""


def descubrir_canales(pagina):
    """Lee los botones con logo de la guia, bajando un poco para que carguen."""
    vistos = {}
    pagina.mouse.move(683, 500)
    for _ in range(6):
        for alt, src in pagina.evaluate(JS_LOGOS):
            m = re.search(r"s-live-([0-9a-f]+)\.png", src)
            if m and alt and alt not in EXCLUIR:
                vistos.setdefault(alt, m.group(1))
        pagina.mouse.wheel(0, 600)
        pagina.wait_for_timeout(700)
    return list(vistos.items())


def volcar_estructura(pagina, prefijo):
    """Guarda como esta armada la pagina (sin llaves) para poder estudiarla."""
    try:
        datos = pagina.evaluate(JS_ESTRUCTURA)
        with open(prefijo + "_imagenes.txt", "w", encoding="utf-8") as f:
            for d in datos:
                f.write(" | ".join(str(x) for x in d) + "\n")
        texto = pagina.evaluate("() => document.body.innerText.slice(0, 5000)")
        with open(prefijo + "_texto.txt", "w", encoding="utf-8") as f:
            f.write(texto)
    except Exception as e:
        print("No se pudo volcar", prefijo, e)


def capturar_canal(contexto, nombre, canal_id, volcar=False, directo=False):
    pagina = contexto.new_page()
    hallados = []

    def al_pedir(peticion):
        u = peticion.url
        ruta = urlsplit(u).path
        if (
            "live-stream-playlist" in ruta
            and (directo or canal_id in ruta)
            and "access_token=" in u
        ):
            hallados.append(u)

    pagina.on("request", al_pedir)
    try:
        if directo:
            pagina.goto(
                URL_DIRECTA % canal_id, wait_until="domcontentloaded", timeout=60000
            )
            pagina.wait_for_timeout(10000)
        else:
            pagina.goto(URL_PAGINA, wait_until="domcontentloaded", timeout=60000)
            pagina.wait_for_timeout(6000)
            boton = pagina.locator(
                "button", has=pagina.locator("img[src*='%s']" % canal_id)
            ).first
            boton.scroll_into_view_if_needed(timeout=8000)
            boton.click(timeout=8000)
            pagina.wait_for_timeout(8000)

        if not hallados:
            for selector in SELECTORES_PLAY:
                try:
                    pagina.click(selector, timeout=3000)
                    break
                except Exception:
                    continue

        espera = 0
        while not hallados and espera < ESPERA_MAX_SEG:
            pagina.wait_for_timeout(1000)
            espera += 1

        if volcar:
            volcar_estructura(pagina, "reproductor")
        if not hallados:
            try:
                pagina.screenshot(path="fallo_%s.png" % canal_id)
            except Exception:
                pass
    except Exception as e:
        print("Fallo", nombre, ":", e)
    finally:
        pagina.close()
    return hallados[0] if hallados else None


def leer_lista_anterior():
    anterior = {}
    try:
        with open(ARCHIVO_LISTA, encoding="utf-8") as f:
            lineas = [l.rstrip("\n") for l in f]
        for i, linea in enumerate(lineas):
            if linea.startswith("#EXTINF") and i + 1 < len(lineas):
                nombre = linea.split(",", 1)[1]
                anterior[nombre] = (linea, lineas[i + 1])
    except FileNotFoundError:
        pass
    return anterior


def main():
    resultados = {}
    informe = []

    with sync_playwright() as p:
        navegador = p.chromium.launch(
            args=["--autoplay-policy=no-user-gesture-required"]
        )
        contexto = navegador.new_context(
            viewport={"width": 1366, "height": 768},
            locale="es-MX",
            timezone_id="America/Mexico_City",
        )

        guia = contexto.new_page()
        guia.goto(URL_PAGINA, wait_until="domcontentloaded", timeout=60000)
        guia.wait_for_timeout(8000)
        canales = descubrir_canales(guia)
        volcar_estructura(guia, "guia")
        try:
            guia.screenshot(path=ARCHIVO_FOTO)
        except Exception:
            pass
        guia.close()

        informe.append("Canales encontrados en la guia: %d" % len(canales))
        for i, (nombre, canal_id) in enumerate(canales):
            url = capturar_canal(contexto, nombre, canal_id, volcar=(i == 0))
            informe.append("%s (%s): %s" % (nombre, canal_id, "OK" if url else "FALLO"))
            if url:
                resultados[nombre] = (canal_id, url)

        for nombre, canal_id in CANALES_DIRECTOS:
            if nombre not in [c[0] for c in canales]:
                canales.append((nombre, canal_id))
            url = capturar_canal(contexto, nombre, canal_id, directo=True)
            informe.append(
                "%s (%s, directo): %s" % (nombre, canal_id, "OK" if url else "FALLO")
            )
            if url:
                resultados[nombre] = (canal_id, url)

        navegador.close()

    with open(ARCHIVO_DEBUG, "w", encoding="utf-8") as f:
        f.write("\n".join(informe) + "\n")

    if not resultados:
        print("No se encontro ningun enlace. La lista anterior se conserva.")
        sys.exit(1)

    anterior = leer_lista_anterior()
    with open(ARCHIVO_LISTA, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for nombre, canal_id in canales:
            if nombre in resultados:
                _, url = resultados[nombre]
                f.write(
                    '#EXTINF:-1 tvg-id="%s" tvg-name="%s" group-title="%s",%s\n'
                    % (canal_id, nombre, GRUPO, nombre)
                )
                f.write(url + "\n")
            elif nombre in anterior:
                f.write(anterior[nombre][0] + "\n")
                f.write(anterior[nombre][1] + "\n")
    print("Canales actualizados:", ", ".join(resultados))


if __name__ == "__main__":
    main()
