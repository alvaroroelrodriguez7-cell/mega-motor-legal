"""2 · Guion: escribe guiones con el gancho en el primer segundo y aprende de los avisos de Retención."""
from __future__ import annotations

import random
import re

from ..almacen import iso
from ..servicios.claude import Claude, ErrorClaude
from .base import Integrante

ESQUEMA_GUION = {
    "type": "object",
    "properties": {
        "tema": {"type": "string"},
        "gancho": {"type": "string", "description": "Primera frase hablada. Se oye en el primer segundo."},
        "gancho_pantalla": {"type": "string", "description": "2-5 palabras grandes visibles desde el fotograma 0."},
        "escenas": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "narracion": {"type": "string"},
                "visual": {"type": "string", "description": "Qué se ve; distinto en cada escena."},
                "palabras_clave": {"type": "array", "items": {"type": "string"}},
                "texto_pantalla": {"type": "string", "description": "Máx. 5 palabras."},
            },
            "required": ["narracion", "visual", "palabras_clave", "texto_pantalla"],
            "additionalProperties": False}},
        "titulos": {"type": "array", "items": {"type": "string"}},
        "descripcion": {"type": "string"},
        "etiquetas": {"type": "array", "items": {"type": "string"}},
        "textos_miniatura": {"type": "array", "items": {"type": "string"}},
        "datos_a_verificar": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["tema", "gancho", "gancho_pantalla", "escenas", "titulos", "descripcion", "etiquetas",
                 "textos_miniatura", "datos_a_verificar"],
    "additionalProperties": False,
}

ESQUEMA_MEJORA = {
    "type": "object",
    "properties": {
        "diagnostico": {"type": "string"},
        "leccion": {"type": "string", "description": "Regla breve y accionable para los próximos guiones."},
        "ganchos_alternativos": {"type": "array", "items": {"type": "string"}},
        "primera_escena_mejorada": {"type": "string"},
    },
    "required": ["diagnostico", "leccion", "ganchos_alternativos", "primera_escena_mejorada"],
    "additionalProperties": False,
}

SISTEMA = """Eres el guionista de un canal de YouTube en español. Escribes guiones originales de vídeos {formato}.
Reglas del gancho (lo más importante del guion):
- El gancho es lo PRIMERO que se oye: nada de saludos, presentaciones, "hoy os traigo" ni "en este vídeo".
- Cabe en un segundo: como máximo {max_palabras} palabras, y las 3 primeras ya enganchan.
- Abre un bucle de curiosidad (dato chocante, contradicción, pregunta o consecuencia) que solo se cierra al final.
- `gancho_pantalla` refuerza el gancho con 2-5 palabras que se ven desde el primer fotograma.
Resto del guion:
- {escenas} escenas, unos {duracion} segundos en total a ritmo rápido (≈2,7 palabras por segundo).
- La narración de la primera escena empieza exactamente con el gancho.
- Cada escena tiene un visual distinto; nunca repitas una escena visual.
- Cada 2-3 escenas, un mini-giro para que no se vayan. Final que cierra el bucle y, si es un short, enlaza con el inicio.
- Contenido original: el vídeo de referencia solo indica qué tema funciona; no copies su guion ni su título.
- Sé riguroso: no inventes datos. Lo que convenga comprobar va en `datos_a_verificar`.
- 5 títulos (≤ 60 caracteres), descripción con 2-3 frases y hashtags, 10-15 etiquetas y 5 textos de miniatura (2-4 palabras).
{lecciones}"""


def _recortar(texto: str, maximo: int, final: str = "…") -> str:
    """Recorta por palabras completas."""
    if len(texto) <= maximo:
        return texto
    return texto[: maximo - len(final)].rsplit(" ", 1)[0].rstrip(" ,:;(") + final


class Guionista(Integrante):
    clave, nombre, puesto = "guion", "Mateo", "Guion"

    def __init__(self, config, almacen):
        super().__init__(config, almacen)
        self.claude = Claude(config["guion"]["modelo"])

    # ---------- elegir tema ----------
    def elegir_tema(self) -> dict:
        usados = set(self.almacen.leer("temas_usados", []))
        for msg in self.pendientes():
            if msg["asunto"].startswith("Tema caliente"):
                self.almacen.marcar_leido(msg["id"])
                v = msg["datos"]["video"]
                if v["id"] not in usados:
                    return {"referencia": v["titulo"], "video_id": v["id"], "nicho": msg["datos"]["nicho"],
                            "multiplo": v.get("multiplo")}
        for t in self.almacen.leer("tendencias", {}).get("temas", []):
            if t["video_id"] not in usados:
                return t
        nichos = self.almacen.leer("canal", {}).get("nichos") or self.config["nichos_candidatos"][:1]
        return {"referencia": nichos[0], "video_id": f"libre-{iso()}", "nicho": nichos[0], "multiplo": None}

    # ---------- escribir ----------
    def _lecciones(self) -> list[str]:
        return [l["leccion"] for l in self.almacen.leer("lecciones_guion", [])[-10:]]

    def escribir(self, tema: dict) -> dict:
        cfg = self.config["guion"]
        self.log(f"Escribiendo guion sobre «{tema['referencia']}» (nicho: {tema['nicho']})…")
        if self.claude.disponible():
            lecciones = self._lecciones()
            sistema = SISTEMA.format(
                formato="short verticales" if self.config.vertical else "horizontales",
                max_palabras=cfg["max_palabras_gancho"], escenas=cfg["escenas"], duracion=cfg["duracion_segundos"],
                lecciones=("Lecciones de los datos de retención del canal (aplícalas):\n- " + "\n- ".join(lecciones))
                if lecciones else "")
            multiplo = f" ({tema['multiplo']}x la media de su canal)" if tema.get("multiplo") else ""
            prompt = (f"Nicho del canal: {tema['nicho']}.\nVídeo de referencia que está funcionando{multiplo}: "
                      f"«{tema['referencia']}».\nEscribe el guion de nuestro vídeo sobre ese tema.")
            try:
                guion = self.claude.json(sistema, prompt, ESQUEMA_GUION, esfuerzo="high")
                guion["autor"] = "claude"
            except ErrorClaude as e:
                self.log(f"Claude no disponible ({e}); uso plantilla.", "aviso")
                guion = self._plantilla(tema)
        else:
            self.log("Sin credenciales de Claude: guion de plantilla (configura `ant auth login`).", "aviso")
            guion = self._plantilla(tema)

        guion = self._asegurar_gancho(guion)
        guion["referencia"] = tema
        self.almacen.guardar("temas_usados", sorted(set(self.almacen.leer("temas_usados", [])) | {tema["video_id"]}))
        self.log(f"Guion listo. Gancho (1.er segundo): «{guion['gancho']}»", "ok")
        return guion

    def _asegurar_gancho(self, guion: dict) -> dict:
        """El gancho debe caber en un segundo y ser lo primero que suena."""
        maximo = self.config["guion"]["max_palabras_gancho"]
        gancho = re.sub(r"^(hola|buenas|hey|qué tal)[^.!?¿¡]*[.!?,]\s*", "", guion["gancho"].strip(), flags=re.I)
        palabras = gancho.split()
        if len(palabras) > maximo:
            gancho = " ".join(palabras[:maximo]).rstrip(",;:") + "…"
        guion["gancho"] = gancho
        primera = guion["escenas"][0]
        if not primera["narracion"].strip().lower().startswith(gancho.lower().rstrip("…")[:20]):
            primera["narracion"] = f"{gancho} {primera['narracion']}"
        return guion

    def _plantilla(self, tema: dict) -> dict:
        """Guion sin IA: estructura correcta, texto genérico. Revísalo antes de publicar."""
        rnd = random.Random(tema["video_id"])
        t = tema["referencia"].rstrip(".")
        gancho = rnd.choice(["Esto no debería ser posible.", "Nadie te contó esta parte.", "¿Y si te dijera que es real?",
                             "Esto pasó de verdad.", "Casi nadie conoce esto."])
        partes = [
            (f"{gancho} Hablamos de {t}.", "plano de apertura impactante", [t], gancho.rstrip(".?¿")),
            ("Parece una historia inventada, pero los datos dicen otra cosa.", "documentos y datos en pantalla", ["datos"], "Los datos"),
            ("Todo empezó con un detalle que casi nadie vio.", "detalle ampliado", ["detalle"], "Un detalle"),
            ("Y ahí viene el giro que lo cambia todo.", "giro visual brusco", ["giro"], "El giro"),
            ("Lo más raro es lo que pasó después.", "línea temporal", ["después"], "Después…"),
            ("Los expertos aún no se ponen de acuerdo.", "dos posturas enfrentadas", ["expertos"], "¿Quién tiene razón?"),
            ("Pero hay una pista que casi todos ignoran.", "pista resaltada", ["pista"], "La pista"),
            ("Y por eso, la próxima vez que lo veas, recuerda esto.", "cierre que conecta con el inicio", ["final"], "Recuérdalo"),
        ][: self.config["guion"]["escenas"]]
        return {
            "tema": t, "gancho": gancho, "gancho_pantalla": gancho.rstrip(".?¿").split(" ", 1)[-1][:28],
            "escenas": [{"narracion": n, "visual": v, "palabras_clave": k, "texto_pantalla": p} for n, v, k, p in partes],
            "titulos": [_recortar(t, 60), _recortar(f"La verdad sobre {t}", 60),
                        _recortar(t, 42) + " (no es lo que crees)", _recortar(f"Nadie habla de esto: {t}", 60),
                        _recortar(t, 48) + " en 1 minuto"],
            "descripcion": f"{t}. Lo que casi nadie cuenta.\n\n#{tema['nicho'].split()[0]} #shorts",
            "etiquetas": [tema["nicho"], _recortar(t, 30, ""), "curiosidades", "datos", "shorts"],
            "textos_miniatura": ["NADIE LO SABE", "ES REAL", "MIRA ESTO", "NO ES BROMA", "¿POSIBLE?"],
            "datos_a_verificar": ["Guion de plantilla: completar con datos reales antes de publicar."],
            "autor": "plantilla",
        }

    # ---------- avisos de Retención ----------
    def revisar_avisos(self) -> int:
        atendidos = 0
        for msg in self.pendientes():
            if msg["de"] != "retencion":
                continue
            d = msg["datos"]
            self.log(f"Aviso de Retención: «{d['titulo']}» pierde gente en el segundo "
                     f"{d['segundo_critico']} ({d['retencion_critica']:.0%}). Analizando…", "aviso")
            mejora = self._analizar_gancho(d)
            lecciones = self.almacen.leer("lecciones_guion", [])
            lecciones.append({"cuando": iso(), "video_id": d["video_id"], **mejora})
            self.almacen.guardar("lecciones_guion", lecciones[-30:])
            producciones = self.almacen.leer("producciones", [])
            for p in producciones:
                if p.get("video_id") == d["video_id"]:
                    p["mejora_guion"] = mejora
            self.almacen.guardar("producciones", producciones)
            self.almacen.marcar_leido(msg["id"])
            self.avisar("retencion", f"Analizado: {d['titulo']}", mejora["leccion"], {"video_id": d["video_id"]})
            self.log(f"Lección aprendida: {mejora['leccion']}", "ok")
            atendidos += 1
        return atendidos

    def _analizar_gancho(self, d: dict) -> dict:
        if self.claude.disponible():
            prompt = (f"Este short pierde al {1 - d['retencion_critica']:.0%} de la audiencia antes del segundo "
                      f"{d['segundo_critico']}.\nGancho: «{d['gancho']}»\nTexto en pantalla: «{d.get('gancho_pantalla', '')}»\n"
                      f"Primera escena: «{d['primera_escena']}»\nCurva (segundo → % que sigue): {d['curva_inicio']}\n"
                      "Diagnostica por qué se van y propone mejoras concretas.")
            try:
                return self.claude.json("Eres un analista de retención de YouTube y guionista experto en ganchos.",
                                        prompt, ESQUEMA_MEJORA, esfuerzo="high")
            except ErrorClaude as e:
                self.log(f"Claude no disponible ({e}); análisis heurístico.", "aviso")
        g = d["gancho"]
        problemas = []
        if len(g.split()) > 6:
            problemas.append("el gancho es largo y tarda en llegar a lo interesante")
        if not re.search(r"[¿?\d]|nadie|nunca|prohib|secreto|error|real", g, re.I):
            problemas.append("no abre una pregunta ni promete un dato concreto")
        if not problemas:
            problemas.append("la promesa del gancho no se ve en pantalla en el primer fotograma")
        return {
            "diagnostico": "; ".join(problemas).capitalize() + ".",
            "leccion": "Gancho de ≤6 palabras con un dato o pregunta concreta, y la imagen que lo demuestra desde el fotograma 0.",
            "ganchos_alternativos": [f"¿Sabías que {d['titulo'][:40].lower()}?", "Esto lo prohibieron por una razón.",
                                     "El 90 % no sabe esto."],
            "primera_escena_mejorada": f"Empezar directamente con la imagen más impactante y el dato: {d['titulo']}.",
        }
