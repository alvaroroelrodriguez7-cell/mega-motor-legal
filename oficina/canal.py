"""Kit del canal: nombre, descripción, palabras clave, avatar y banner según el nicho elegido."""
from __future__ import annotations

import json
import random

from PIL import Image, ImageDraw

from .almacen import Almacen
from .config import Config
from .equipo.animacion import PALETAS, _rgb
from .medios import fuente, partir_texto
from .servicios.claude import Claude, ErrorClaude

ESQUEMA_CANAL = {
    "type": "object",
    "properties": {
        "nombres": {"type": "array", "items": {"type": "string"}},
        "nombre_recomendado": {"type": "string"},
        "eslogan": {"type": "string"},
        "descripcion": {"type": "string"},
        "palabras_clave": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["nombres", "nombre_recomendado", "eslogan", "descripcion", "palabras_clave"],
    "additionalProperties": False,
}

PASOS = """# Cómo dar de alta el canal (lo haces tú: requiere tu cuenta de Google)

1. Entra en https://www.youtube.com con tu cuenta de Google → foto de perfil → «Crear un canal».
   Usa el nombre recomendado: **{nombre}** (o uno de los alternativos).
2. Personalización (YouTube Studio → Personalización):
   - Foto: `avatar.png` · Banner: `banner.png` · Descripción y palabras clave: `kit.json`.
3. Verifica el canal por teléfono en https://www.youtube.com/verify
   (necesario para miniaturas personalizadas, que pone el integrante de Studio).
4. Conecta la oficina con el canal: sigue «Conectar YouTube» en el README.md del repositorio.
5. Copia las horas en las que tu audiencia está conectada (Studio → Estadísticas → Audiencia)
   en `config.json` → `studio.horas_audiencia` cuando el canal tenga datos.
"""


def crear_kit(config: Config, almacen: Almacen) -> dict:
    nichos = almacen.leer("canal", {}).get("nichos")
    if not nichos:
        raise RuntimeError("Aún no hay nicho elegido. Ejecuta antes: python -m oficina tendencias")
    nicho = nichos[0]
    claude = Claude(config["guion"]["modelo"])
    kit = None
    if claude.disponible():
        try:
            kit = claude.json(
                "Eres estratega de canales de YouTube en español.",
                f"Nicho del canal: {', '.join(nichos)}. Formato: {'shorts verticales' if config.vertical else 'vídeos largos'}. "
                "Propón 5 nombres cortos, memorables y fáciles de buscar (sin marcas ni nombres de personas reales), "
                "el recomendado, un eslogan de ≤6 palabras, una descripción del canal (≤900 caracteres, con las "
                "palabras clave de forma natural) y 10-15 palabras clave.", ESQUEMA_CANAL, esfuerzo="medium")
        except ErrorClaude as e:
            almacen.registrar("Oficina", f"Kit sin IA ({e}).", "aviso")
    if not kit:
        base = nicho.split()[-1].capitalize()
        nombres = [f"{base} en 60", f"Mega {base}", f"{base} Exprés", f"El Dato {base}", f"{base} Sin Filtro"]
        kit = {"nombres": nombres, "nombre_recomendado": nombres[0], "eslogan": "Lo que nadie te cuenta, en un minuto",
               "descripcion": f"Vídeos cortos de {nicho}: datos sorprendentes, contados rápido y bien. "
                              "Un vídeo nuevo cada día.",
               "palabras_clave": [nicho, base.lower(), "shorts", "curiosidades", "datos"]}

    carpeta = config.dir_salida / "canal"
    carpeta.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(kit["nombre_recomendado"])
    c1, c2, acento, texto = PALETAS[rnd.randrange(len(PALETAS))]

    def degradado(w, h):
        img = Image.new("RGB", (w, h))
        a, b = _rgb(c1), _rgb(c2)
        d = ImageDraw.Draw(img)
        for y in range(h):
            t = y / h
            d.line((0, y, w, y), fill=tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3)))
        return img

    avatar = degradado(800, 800)
    d = ImageDraw.Draw(avatar)
    iniciales = "".join(p[0] for p in kit["nombre_recomendado"].split()[:2]).upper()
    d.ellipse((90, 90, 710, 710), outline=acento, width=28)
    f = fuente(300, gruesa=True)
    d.text((400, 400), iniciales, font=f, fill=texto, anchor="mm", stroke_width=8, stroke_fill="#000000")
    avatar.save(carpeta / "avatar.png")

    banner = degradado(2560, 1440)
    d = ImageDraw.Draw(banner)
    zona = (507, 508, 2053, 931)  # zona segura visible en todos los dispositivos (1546x423)
    d.rectangle((zona[0], zona[3] - 18, zona[2], zona[3] - 6), fill=acento)
    f1, f2 = fuente(150, gruesa=True), fuente(64)
    d.text((1280, 650), kit["nombre_recomendado"].upper(), font=f1, fill=texto, anchor="mm",
           stroke_width=6, stroke_fill="#000000")
    for i, linea in enumerate(partir_texto(kit["eslogan"], f2, zona[2] - zona[0])[:2]):
        d.text((1280, 800 + i * 74), linea, font=f2, fill=texto, anchor="mm")
    banner.save(carpeta / "banner.png")

    kit["nicho"] = nichos
    (carpeta / "kit.json").write_text(json.dumps(kit, ensure_ascii=False, indent=2), encoding="utf-8")
    (carpeta / "PASOS.md").write_text(PASOS.format(nombre=kit["nombre_recomendado"]), encoding="utf-8")
    canal = almacen.leer("canal", {})
    canal.update(nombre=kit["nombre_recomendado"], kit=str(carpeta))
    almacen.guardar("canal", canal)
    almacen.registrar("Oficina", f"Kit del canal listo: «{kit['nombre_recomendado']}» en {carpeta}", "ok")
    return kit
