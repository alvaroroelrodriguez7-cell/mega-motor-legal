"""Configuración de la oficina.

Orden de prioridad: valores por defecto < config.json < variables de entorno (.env).
Las claves secretas (API keys, tokens) SOLO van en variables de entorno o en .env,
nunca en config.json.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

POR_DEFECTO: dict = {
    "canal": {
        "nombre": "",                      # se propone con `python -m oficina canal`
        "idioma": "es",
        "region": "ES",
        "zona_horaria": "Europe/Madrid",
        "formato": "short",                # short (vertical 9:16) | largo (horizontal 16:9)
    },
    # Nichos que vigila Tendencias. Elige el que más tendencia tenga.
    "nichos_candidatos": [
        "curiosidades del mundo",
        "misterios sin resolver",
        "historia oscura",
        "inteligencia artificial",
        "finanzas personales",
        "datos de ciencia",
        "casos reales true crime",
        "coches y motor",
        "psicología y comportamiento",
        "espacio y universo",
    ],
    "tendencias": {
        "dias_ventana": 7,           # vídeos publicados en los últimos N días
        "videos_por_nicho": 25,
        "videos_media_canal": 20,    # últimos N vídeos del canal para calcular su media
        "factor_alarma": 10,         # alarma si un vídeo hace N veces la media de su canal
        "nichos_a_trabajar": 1,      # cuántos nichos ganadores trabaja el canal (pueden ser varios)
        "cache_canales_horas": 24,
    },
    "guion": {
        "modelo": "claude-opus-5-5",
        "duracion_segundos": 45,
        "escenas": 8,
        "max_palabras_gancho": 8,    # lo que cabe en ~1 segundo de locución rápida + texto en pantalla
    },
    "voz": {
        "proveedor": "auto",         # auto | elevenlabs | openai | espeak | silencio
        "elevenlabs_voz": "pNInz6obpgDQGcFmaJgB",
        "elevenlabs_modelo": "eleven_multilingual_v2",
        "openai_voz": "onyx",
        "openai_modelo": "gpt-4o-mini-tts",
        "palabras_por_segundo": 2.7, # solo para estimar duraciones sin voz real
        "musica_fondo": "",          # ruta a un mp3/wav propio (opcional)
        "volumen_musica": 0.12,
    },
    "animacion": {
        "ancho": 1080,
        "alto": 1920,
        "fps": 30,
        "fondos": "procedural",      # procedural | pexels (clips de stock, nunca repetidos)
        "crf": 20,
    },
    "miniaturas": {
        "versiones": 10,
        "usar_claude": True,          # puntuación con visión de Claude además de la heurística
        "finalistas_prueba_real": 3,  # cuántas rota Studio en la prueba con datos reales
        "horas_por_variante": 24,
    },
    "studio": {
        "privacidad": "public",       # estado final al llegar la hora de publicación
        "horas_audiencia": [],        # p. ej. [19, 21]: cópialas de YouTube Studio > Audiencia
        "horas_por_defecto": [18, 20],
        "adelanto_minutos": 0,        # publicar N minutos antes del pico de audiencia
        "categoria": "27",            # 27 = Educación, 24 = Entretenimiento, 2 = Motor
        "contenido_sintetico": True,  # etiqueta "contenido alterado o sintético" de YouTube
        "videos_por_dia": 1,
    },
    "retencion": {
        "segundo_critico": 3,
        "umbral": 0.70,               # si en el segundo 3 queda menos del 70 % → aviso al guionista
        "horas_minimas": 48,          # YouTube tarda ~2 días en dar la curva de retención
        "dias_seguimiento": 7,
    },
    "vigilancia": {
        "cada_horas": 6,
        "hora_produccion": 9,
    },
}

SECRETOS = (
    "ANTHROPIC_API_KEY",
    "ELEVENLABS_API_KEY",
    "OPENAI_API_KEY",
    "PEXELS_API_KEY",
    "ALARMA_WEBHOOK_URL",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)


def _mezclar(base: dict, encima: dict) -> dict:
    for k, v in encima.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _mezclar(base[k], v)
        else:
            base[k] = v
    return base


def cargar_env(ruta: Path) -> None:
    """Lee un .env sencillo (CLAVE=valor) sin pisar variables ya definidas."""
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))


class Config(dict):
    """Diccionario de configuración con rutas de trabajo y modo demo."""

    def __init__(self, datos: dict, raiz: Path, demo: bool):
        super().__init__(datos)
        self.raiz = raiz
        self.demo = demo
        self.dir_datos = raiz / "datos"
        self.dir_salida = raiz / "salida"
        self.dir_secretos = raiz / "secretos"
        for d in (self.dir_datos, self.dir_salida, self.dir_secretos):
            d.mkdir(parents=True, exist_ok=True)

    def secreto(self, nombre: str) -> str:
        return os.environ.get(nombre, "").strip()

    @property
    def vertical(self) -> bool:
        return self["canal"]["formato"] == "short"


def cargar(raiz: Path | None = None, demo: bool = False, extra: dict | None = None) -> Config:
    raiz = Path(raiz or os.environ.get("OFICINA_RAIZ") or RAIZ)
    cargar_env(raiz / ".env")
    datos = copy.deepcopy(POR_DEFECTO)
    ruta = raiz / "config.json"
    if ruta.exists():
        _mezclar(datos, json.loads(ruta.read_text(encoding="utf-8")))
    if extra:
        _mezclar(datos, extra)
    if datos["canal"]["formato"] == "largo" and not (extra or {}).get("animacion"):
        anim = datos["animacion"]
        if anim["ancho"] < anim["alto"]:
            anim["ancho"], anim["alto"] = anim["alto"], anim["ancho"]
    demo = demo or os.environ.get("OFICINA_DEMO") == "1"
    return Config(datos, raiz, demo)
