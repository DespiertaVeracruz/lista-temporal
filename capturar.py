"""
Robot que abre la pagina de TV Azteca, deja que el reproductor pida el
enlace temporal del canal y lo guarda en lista-temporal.m3u8.

Prueba inicial: solo Azteca Noticias (el canal que carga por defecto).
"""
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

URL_PAGINA = "https://envivo.tvazteca.com/epg"
NOMBRE_CANAL = "Azteca Noticias"
ARCHIVO_LISTA = "lista-temporal.m3u8"
ARCHIVO_DEBUG = "debug.txt"
ARCHIVO_FOTO = "pantalla.png"
ESPERA_MAX_SEG = 40

SELECTORES_PLAY = [
    'button[aria-label*="eproducir" i]',
    'button[aria-label*="play" i]',
    '[class*="play" i]',
    "video",
]


def main():
    enlaces = []
    movimientos = []  # solo dominio y ruta, SIN llaves

    with sync_playwright() as p:
        navegador = p.chromium.launch(
            args=["--autoplay-policy=no-user-gesture-required"]
        )
        contexto = navegador.new_context(
            viewport={"width": 1366, "height": 768},
            locale="es-MX",
            timezone_id="America/Mexico_City",
        )
        pagina = contexto.new_page()

        def al_pedir(peticion):
            u = peticion.url
            partes = urlsplit(u)
            if "mdstrm.com" in partes.netloc or ".m3u8" in partes.path:
                movimientos.append(partes.netloc + partes.path)
            if (
                "live-stream-playlist" in partes.path
                and ".m3u8" in partes.path
                and "access_token=" in u
            ):
                enlaces.append(u)

        pagina.on("request", al_pedir)

        pagina.goto(URL_PAGINA, wait_until="domcontentloaded", timeout=60000)
        pagina.wait_for_timeout(8000)

        # --- Exploracion: guardar como esta armada la guia (sin llaves) ---
        try:
            datos = pagina.evaluate("""() => {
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
            }""")
            with open("canales.txt", "w", encoding="utf-8") as f:
                for d in datos:
                    f.write(" | ".join(str(x) for x in d) + "\n")
            html = pagina.content()
            import re
            html = re.sub(r"<script.*?</script>", "", html, flags=re.S)
            html = re.sub(r"<style.*?</style>", "", html, flags=re.S)
            with open("pagina.html", "w", encoding="utf-8") as f:
                f.write(html)
        except Exception as e:
            print("No se pudo guardar la estructura:", e)
        # ------------------------------------------------------------------
        for intento in (
            lambda: pagina.get_by_text("Hechos en vivo", exact=False).first.click(timeout=5000),
            lambda: pagina.get_by_text("Azteca Noticias", exact=False).first.click(timeout=5000),
            lambda: pagina.get_by_role("link", name="En vivo").first.click(timeout=5000),
        ):
            try:
                intento()
                break
            except Exception:
                continue
        pagina.wait_for_timeout(8000)

        # Si el video no arranca solo, intentamos darle play.
        if not enlaces:
            for selector in SELECTORES_PLAY:
                try:
                    pagina.click(selector, timeout=3000)
                    break
                except Exception:
                    continue

        espera = 0
        while not enlaces and espera < ESPERA_MAX_SEG:
            pagina.wait_for_timeout(1000)
            espera += 1

        try:
            pagina.screenshot(path=ARCHIVO_FOTO)
        except Exception:
            pass

        navegador.close()

    with open(ARCHIVO_DEBUG, "w", encoding="utf-8") as f:
        f.write("Peticiones vistas (sin llaves):\n")
        for m in dict.fromkeys(movimientos):
            f.write(m + "\n")
        f.write("\nEnlaces con llave encontrados: %d\n" % len(enlaces))

    if not enlaces:
        print("No se encontro ningun enlace. La lista anterior se conserva.")
        sys.exit(1)

    enlace = enlaces[0]
    with open(ARCHIVO_LISTA, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        f.write(
            '#EXTINF:-1 tvg-name="%s" group-title="Temporal",%s\n'
            % (NOMBRE_CANAL, NOMBRE_CANAL)
        )
        f.write(enlace + "\n")
    print("Enlace guardado para", NOMBRE_CANAL)


if __name__ == "__main__":
    main()
