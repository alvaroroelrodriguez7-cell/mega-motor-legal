"""4 · Animación: cada escena tiene una combinación visual única en toda la historia del canal
(paleta + fondo + movimiento de cámara + partículas + animación de texto + composición).
Las combinaciones usadas se guardan y no se repiten nunca. Con fondos de Pexels, además,
ningún clip se usa dos veces."""
from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw

from ..medios import ffmpeg, fuente, partir_texto
from .base import Integrante

PALETAS = [  # (color 1, color 2, acento, texto)
    ("#0f2027", "#2c5364", "#ffd400", "#ffffff"), ("#200122", "#6f0000", "#ff9f1c", "#ffffff"),
    ("#141e30", "#243b55", "#00e5ff", "#ffffff"), ("#0b0c10", "#1f2833", "#66fcf1", "#ffffff"),
    ("#3a1c71", "#d76d77", "#ffaf7b", "#ffffff"), ("#000428", "#004e92", "#ffea00", "#ffffff"),
    ("#1d2b64", "#f8cdda", "#ff3864", "#111111"), ("#232526", "#414345", "#ff2e63", "#ffffff"),
    ("#16222a", "#3a6073", "#f9d423", "#ffffff"), ("#4b134f", "#c94b4b", "#fff176", "#ffffff"),
    ("#0f0c29", "#302b63", "#24c6dc", "#ffffff"), ("#1a2a6c", "#b21f1f", "#fdbb2d", "#ffffff"),
    ("#fceabb", "#f8b500", "#c0392b", "#111111"), ("#e0eafc", "#cfdef3", "#5b3fd6", "#111111"),
    ("#2b5876", "#4e4376", "#7cffcb", "#ffffff"), ("#093028", "#237a57", "#f4ff61", "#ffffff"),
    ("#42275a", "#734b6d", "#ffd3b6", "#ffffff"), ("#000000", "#434343", "#ff0000", "#ffffff"),
    ("#ff512f", "#dd2476", "#ffffff", "#ffffff"), ("#11998e", "#38ef7d", "#0b3d2e", "#0b0b0b"),
    ("#2c3e50", "#4ca1af", "#ff6f61", "#ffffff"), ("#3e5151", "#decba4", "#8b0000", "#111111"),
    ("#1e130c", "#9a8478", "#ffcc00", "#ffffff"), ("#360033", "#0b8793", "#e9ff70", "#ffffff"),
]
FONDOS = ["lineal", "diagonal", "radial", "bandas", "malla", "ondas"]
MOVIMIENTOS = ["zoom_in", "zoom_out", "paneo_izq", "paneo_der", "paneo_arriba", "paneo_abajo", "rotacion", "respiracion"]
PARTICULAS = ["burbujas", "cuadrados", "triangulos", "lineas", "anillos", "estrellas", "confeti", "ninguna"]
TEXTOS = ["pop", "deslizar", "maquina", "palabra", "rebote"]
POSICIONES = ["arriba", "centro", "abajo"]
MARGEN = 1.3  # el fondo se pinta un 30 % más grande para poder mover la cámara


def _rgb(hexa: str) -> tuple[int, int, int]:
    return tuple(int(hexa[i:i + 2], 16) for i in (1, 3, 5))


def _suave(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


class Animacion(Integrante):
    clave, nombre, puesto = "animacion", "Leo", "Animación"

    # ---------- escenas únicas ----------
    def elegir_estilos(self, n: int, semilla: str) -> list[dict]:
        usados = set(self.almacen.leer("escenas_usadas", []))
        rnd = random.Random(semilla)
        estilos, anterior = [], None
        for _ in range(n):
            for _intento in range(5000):
                e = {"paleta": rnd.randrange(len(PALETAS)), "fondo": rnd.choice(FONDOS),
                     "movimiento": rnd.choice(MOVIMIENTOS), "particulas": rnd.choice(PARTICULAS),
                     "texto": rnd.choice(TEXTOS), "posicion": rnd.choice(POSICIONES)}
                huella = "|".join(str(e[k]) for k in ("paleta", "fondo", "movimiento", "particulas", "texto", "posicion"))
                contrasta = anterior is None or (e["paleta"] != anterior["paleta"] and e["movimiento"] != anterior["movimiento"])
                if huella not in usados and contrasta:
                    break
            else:
                raise RuntimeError("Se agotaron las combinaciones de escena: amplía PALETAS o FONDOS.")
            e["huella"], e["semilla"] = huella, rnd.randrange(2**31)
            usados.add(huella)
            estilos.append(e)
            anterior = e
        return estilos

    def _registrar(self, estilos: list[dict]) -> None:
        usados = self.almacen.leer("escenas_usadas", [])
        usados.extend(e["huella"] for e in estilos)
        self.almacen.guardar("escenas_usadas", usados)
        clips = self.almacen.leer("clips_usados", [])
        clips.extend(e["clip_id"] for e in estilos if e.get("clip_id"))
        self.almacen.guardar("clips_usados", sorted(set(clips)))

    # ---------- fondos ----------
    def _fondo_procedural(self, e: dict, w: int, h: int) -> Image.Image:
        c1, c2, acento, _ = (np.array(_rgb(c), dtype=np.float32) for c in PALETAS[e["paleta"]])
        rnd = np.random.default_rng(e["semilla"])
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        x, y = x / w, y / h
        tipo = e["fondo"]
        if tipo == "lineal":
            t = y
        elif tipo == "diagonal":
            t = (x + y) / 2
        elif tipo == "radial":
            cx, cy = rnd.uniform(0.3, 0.7, 2)
            t = np.clip(np.hypot(x - cx, (y - cy) * h / w) * 1.6, 0, 1)
        elif tipo == "bandas":
            t = (y + 0.08 * np.sin(x * rnd.uniform(6, 14) + y * 3)) % 1
            t = 0.5 + 0.5 * np.sin(t * math.tau * rnd.integers(2, 5))
        elif tipo == "malla":
            t = y * 0.8 + 0.2 * (((x * 18).astype(int) + (y * 32).astype(int)) % 2)
        else:  # ondas
            f1, f2 = rnd.uniform(3, 9, 2)
            t = 0.5 + 0.25 * np.sin(x * f1 * math.pi) + 0.25 * np.sin(y * f2 * math.pi + x * 2)
        t = np.clip(t, 0, 1)[..., None]
        img = c1 * (1 - t) + c2 * t
        # Brillo del acento en una zona aleatoria y grano fino.
        ax, ay = rnd.uniform(0.15, 0.85, 2)
        brillo = np.exp(-(((x - ax) ** 2) + ((y - ay) * h / w) ** 2) / 0.04)[..., None] * 0.35
        img = img * (1 - brillo) + acento * brillo
        img += rnd.normal(0, 3.5, img.shape[:2])[..., None]
        return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))

    def _clip_pexels(self, e: dict, consulta: str, destino: Path) -> Path | None:
        clave = self.config.secreto("PEXELS_API_KEY")
        if not clave:
            return None
        usados = set(self.almacen.leer("clips_usados", []))
        orient = "portrait" if self.config.vertical else "landscape"
        try:
            r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": clave},
                             params={"query": consulta, "orientation": orient, "per_page": 30, "locale": "es-ES"},
                             timeout=30)
            r.raise_for_status()
            for v in r.json().get("videos", []):
                cid = f"pexels:{v['id']}"
                if cid in usados:
                    continue
                archivos = sorted((f for f in v["video_files"] if f.get("width")), key=lambda f: f["width"])
                elegido = next((f for f in archivos if f["width"] >= 720), archivos[-1] if archivos else None)
                if not elegido:
                    continue
                destino.write_bytes(requests.get(elegido["link"], timeout=120).content)
                e["clip_id"] = cid
                e["huella"] += f"|{cid}"
                return destino
        except requests.RequestException as ex:
            self.log(f"Pexels no disponible ({ex}); fondo procedural.", "aviso")
        return None

    @staticmethod
    def _leer_clip(ruta: Path, w: int, h: int, fps: int, segundos: float):
        proc = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-stream_loop", "-1", "-i", str(ruta), "-t", f"{segundos + 1:.2f}",
             "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps}",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        tam = w * h * 3
        ultimo = None
        try:
            while True:
                datos = proc.stdout.read(tam)
                if len(datos) == tam:
                    ultimo = Image.frombytes("RGB", (w, h), datos)
                yield ultimo
        finally:
            proc.kill()

    # ---------- cámara, partículas y texto ----------
    @staticmethod
    def _camara(fondo: Image.Image, e: dict, p: float, w: int, h: int, punch: float) -> Image.Image:
        W, H = fondo.size
        mov, q = e["movimiento"], _suave(p)
        escala, dx, dy, ang = 1.0, 0.0, 0.0, 0.0
        if mov == "zoom_in":
            escala = 1 + 0.22 * q
        elif mov == "zoom_out":
            escala = 1.22 - 0.22 * q
        elif mov == "paneo_izq":
            dx = 0.5 - q
        elif mov == "paneo_der":
            dx = q - 0.5
        elif mov == "paneo_arriba":
            dy = 0.5 - q
        elif mov == "paneo_abajo":
            dy = q - 0.5
        elif mov == "rotacion":
            ang, escala = -4 + 8 * q, 1.1
        else:  # respiracion
            escala = 1.08 + 0.06 * math.sin(p * math.tau * 1.5)
        escala *= 1 + 0.06 * punch  # golpe de zoom al entrar en la escena
        vw, vh = w / escala, h / escala
        cx = W / 2 + dx * (W - vw) * 0.9
        cy = H / 2 + dy * (H - vh) * 0.9
        caja = (cx - vw / 2, cy - vh / 2, cx + vw / 2, cy + vh / 2)
        img = fondo.resize((w, h), Image.BILINEAR, box=caja)
        if ang:
            img = img.rotate(ang, resample=Image.BILINEAR, expand=False, fillcolor=fondo.getpixel((0, 0)))
        return img

    @staticmethod
    def _particulas(e: dict, w: int, h: int, n: int = 26) -> list[dict]:
        rnd = random.Random(e["semilla"])
        return [{"x": rnd.random(), "y": rnd.random(), "r": rnd.uniform(0.008, 0.045), "v": rnd.uniform(0.03, 0.18),
                 "fase": rnd.random() * math.tau, "a": rnd.randint(40, 120)} for _ in range(n)]

    @staticmethod
    def _dibujar_particulas(capa: ImageDraw.ImageDraw, e: dict, parts: list[dict], t: float, w: int, h: int):
        tipo = e["particulas"]
        if tipo == "ninguna":
            return
        acento = _rgb(PALETAS[e["paleta"]][2])
        for q in parts:
            x = (q["x"] + 0.03 * math.sin(t * 1.3 + q["fase"])) * w
            y = ((q["y"] - q["v"] * t) % 1.0) * h
            r = q["r"] * w
            col = (*acento, q["a"])
            if tipo == "burbujas":
                capa.ellipse((x - r, y - r, x + r, y + r), fill=col)
            elif tipo == "anillos":
                capa.ellipse((x - r, y - r, x + r, y + r), outline=col, width=max(2, int(r / 6)))
            elif tipo == "cuadrados":
                capa.regular_polygon((x, y, r), 4, rotation=(t * 40 + q["fase"] * 50) % 360, fill=col)
            elif tipo == "triangulos":
                capa.regular_polygon((x, y, r), 3, rotation=(t * 60 + q["fase"] * 50) % 360, outline=col, width=3)
            elif tipo == "estrellas":
                capa.regular_polygon((x, y, r * 0.5), 5, rotation=(t * 30) % 360, fill=col)
            elif tipo == "lineas":
                capa.line((x - r * 2, y, x + r * 2, y), fill=col, width=max(2, int(r / 4)))
            else:  # confeti
                capa.rectangle((x, y, x + r * 0.5, y + r), fill=(*_rgb(PALETAS[(e["paleta"] + int(q["fase"])) % len(PALETAS)][2]), q["a"]))

    def _capa_titular(self, texto: str, e: dict, w: int) -> Image.Image:
        _, _, acento, color = PALETAS[e["paleta"]]
        fnt = fuente(int(w * 0.105), gruesa=True)
        lineas = partir_texto(texto.upper(), fnt, int(w * 0.86), separador="  ")
        alto_linea = int(fnt.size * 1.12)
        capa = Image.new("RGBA", (w, alto_linea * len(lineas) + 40), (0, 0, 0, 0))
        d = ImageDraw.Draw(capa)
        for i, linea in enumerate(lineas):
            ancho = fnt.getlength(linea)
            x, y = (w - ancho) / 2, 20 + i * alto_linea
            if i == 0 and e["texto"] in ("pop", "rebote"):  # banda de color tras la primera línea
                d.rectangle((x - 18, y + alto_linea * 0.12, x + ancho + 18, y + alto_linea * 0.98), fill=(*_rgb(acento), 230))
            d.text((x, y), linea, font=fnt, fill=color, stroke_width=max(3, w // 200), stroke_fill="#000000")
        return capa

    def _subtitulo(self, texto: str, w: int, cache: dict) -> Image.Image:
        if texto not in cache:
            fnt = fuente(int(w * 0.068), gruesa=True)
            lineas = partir_texto(texto, fnt, int(w * 0.84))
            alto = int(fnt.size * 1.15)
            capa = Image.new("RGBA", (w, alto * len(lineas) + 20), (0, 0, 0, 0))
            d = ImageDraw.Draw(capa)
            for i, l in enumerate(lineas):
                d.text(((w - fnt.getlength(l)) / 2, 10 + i * alto), l, font=fnt, fill="#ffffff",
                       stroke_width=max(4, w // 150), stroke_fill="#000000")
            cache[texto] = capa
        return cache[texto]

    @staticmethod
    def _trozos(narracion: str, duracion: float, por_trozo: int = 4) -> list[tuple[float, str]]:
        """Subtítulos de 4 palabras repartidos según la longitud de cada trozo."""
        palabras = narracion.split()
        trozos = [" ".join(palabras[i:i + por_trozo]) for i in range(0, len(palabras), por_trozo)]
        total = sum(len(t) for t in trozos) or 1
        out, t = [], 0.0
        for tr in trozos:
            out.append((t, tr))
            t += duracion * len(tr) / total
        return out

    def _componer(self, base: Image.Image, titular: Image.Image, e: dict, t: float, es_gancho: bool,
                  w: int, h: int) -> None:
        y_base = {"arriba": 0.12, "centro": 0.36, "abajo": 0.52}[e["posicion"]] * h
        estilo = e["texto"]
        # El gancho se ve completo desde el fotograma 0: sin animación de entrada.
        p = 1.0 if es_gancho else min(t / 0.35, 1.0)
        escala, dx, dy, recorte = 1.0, 0, 0, 1.0
        if estilo == "pop":
            escala = 0.6 + 0.4 * _suave(p) + 0.08 * math.sin(math.pi * p)
        elif estilo == "deslizar":
            dx = int((1 - _suave(p)) * w)
        elif estilo == "rebote":
            dy = int(-(1 - p) * h * 0.25 * abs(math.cos(p * math.pi * 2.5)))
        elif estilo == "maquina":
            recorte = 1.0 if es_gancho else min(t / 0.8, 1.0)
        elif estilo == "palabra":
            escala = 1.0 + 0.04 * math.sin(t * 6)
        capa = titular
        if recorte < 1.0:
            capa = titular.crop((0, 0, max(1, int(titular.width * recorte)), titular.height))
        if escala != 1.0:
            capa = capa.resize((max(1, int(capa.width * escala)), max(1, int(capa.height * escala))), Image.BILINEAR)
        x = (w - titular.width * escala) / 2 + dx
        base.alpha_composite(capa, (int(x), int(y_base + dy)))

    # ---------- render ----------
    def animar(self, guion: dict, voz: dict, carpeta: Path, ident: str) -> dict:
        cfg = self.config["animacion"]
        w, h, fps = cfg["ancho"], cfg["alto"], cfg["fps"]
        estilos = self.elegir_estilos(len(guion["escenas"]), ident)
        dir_fondos = carpeta / "fondos"
        dir_fondos.mkdir(parents=True, exist_ok=True)
        salida = carpeta / "video.mp4"
        total_frames = math.ceil(voz["duracion"] * fps)

        cod = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
             "-r", str(fps), "-i", "-", "-i", voz["audio"], "-c:v", "libx264", "-preset", "veryfast",
             "-crf", str(cfg["crf"]), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest",
             "-movflags", "+faststart", str(salida)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        cache_subs: dict = {}
        frame_global = 0
        try:
            for i, (escena, e, tiempo) in enumerate(zip(guion["escenas"], estilos, voz["tiempos"])):
                fin_frame = total_frames if i == len(estilos) - 1 else round(tiempo["fin"] * fps)
                n_frames = max(fin_frame - frame_global, 1)
                dur = n_frames / fps
                clip = None
                if cfg["fondos"] == "pexels":
                    consulta = " ".join(escena["palabras_clave"][:3]) or escena["visual"]
                    ruta = self._clip_pexels(e, consulta, dir_fondos / f"clip_{i + 1:02d}.mp4")
                    if ruta:
                        clip = self._leer_clip(ruta, w, h, fps, dur)
                fotograma = dir_fondos / f"escena_{i + 1:02d}.jpg"  # lo reutiliza Miniaturas
                fondo = None
                if clip:
                    ffmpeg("-ss", "0.5", "-i", ruta, "-frames:v", "1", "-q:v", "3", fotograma)
                else:
                    fondo = self._fondo_procedural(e, int(w * MARGEN), int(h * MARGEN))
                    fondo.save(fotograma, quality=90)
                es_gancho = i == 0
                titular = self._capa_titular(guion["gancho_pantalla"] if es_gancho else escena["texto_pantalla"], e, w)
                parts = self._particulas(e, w, h)
                trozos = self._trozos(escena["narracion"], dur)
                for k in range(n_frames):
                    t = k / fps
                    if clip:
                        base = next(clip).convert("RGBA")
                        base = Image.blend(base, Image.new("RGBA", base.size, (0, 0, 0, 255)), 0.35)
                    else:
                        base = self._camara(fondo, e, k / n_frames, w, h, max(0.0, 1 - t / 0.15)).convert("RGBA")
                    capa = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                    self._dibujar_particulas(ImageDraw.Draw(capa), e, parts, t, w, h)
                    base.alpha_composite(capa)
                    self._componer(base, titular, e, t, es_gancho, w, h)
                    actual = next((tx for ini, tx in reversed(trozos) if t >= ini), trozos[0][1] if trozos else "")
                    if actual:
                        sub = self._subtitulo(actual, w, cache_subs)
                        base.alpha_composite(sub, (0, int(h * 0.78 if self.config.vertical else h * 0.8)))
                    cod.stdin.write(base.convert("RGB").tobytes())
                    frame_global += 1
            cod.stdin.close()
            cod.wait()
        except BrokenPipeError:
            pass
        errores = cod.stderr.read().decode(errors="replace")
        cod.stderr.close()
        if cod.wait():
            raise RuntimeError(f"ffmpeg no pudo montar el vídeo: {errores[-600:]}")
        self._registrar(estilos)
        self.log(f"Vídeo montado: {len(estilos)} escenas únicas, {frame_global} fotogramas ({w}x{h}).", "ok")
        return {"video": str(salida), "escenas": [{k: v for k, v in e.items() if k != "semilla"} for e in estilos],
                "fondos": str(dir_fondos)}
