"""La oficina: coordina al equipo y guarda el registro de producciones."""
from __future__ import annotations

import json
import re
import time
import unicodedata
from datetime import datetime

from .almacen import Almacen, ahora, iso
from .config import Config
from .equipo import EQUIPO, Animacion, Guionista, Miniaturas, Retencion, Studio, Tendencias, Voz
from .medios import comprobar_ffmpeg


def _slug(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40] or "video"


class Oficina:
    def __init__(self, config: Config):
        self.config = config
        self.almacen = Almacen(config.dir_datos)
        self.tendencias = Tendencias(config, self.almacen)
        self.guionista = Guionista(config, self.almacen)
        self.voz = Voz(config, self.almacen)
        self.animacion = Animacion(config, self.almacen)
        self.miniaturas = Miniaturas(config, self.almacen)
        self.studio = Studio(config, self.almacen)
        self.retencion = Retencion(config, self.almacen)

    # ---------- producción de un vídeo ----------
    def producir(self, tema_libre: str | None = None) -> dict:
        comprobar_ffmpeg()
        self.guionista.revisar_avisos()  # primero aplica lo aprendido de Retención
        if tema_libre:
            nicho = (self.almacen.leer("canal", {}).get("nichos") or [tema_libre])[0]
            tema = {"referencia": tema_libre, "video_id": f"libre-{_slug(tema_libre)}", "nicho": nicho, "multiplo": None}
        else:
            tema = self.guionista.elegir_tema()

        ident = f"{datetime.now():%Y%m%d-%H%M%S}-{_slug(tema['referencia'])}"
        carpeta = self.config.dir_salida / "producciones" / ident
        carpeta.mkdir(parents=True, exist_ok=True)

        guion = self.guionista.escribir(tema)
        (carpeta / "guion.json").write_text(json.dumps(guion, ensure_ascii=False, indent=2), encoding="utf-8")
        voz = self.voz.grabar(guion, carpeta)
        anim = self.animacion.animar(guion, voz, carpeta, ident)
        minis = self.miniaturas.crear(guion, anim, carpeta, ident)
        pub = self.studio.publicar(guion, anim, minis, voz["duracion"])

        produccion = {
            "id": ident, "creado": iso(), "carpeta": str(carpeta), "titulo": pub["titulo"], "tema": tema,
            "nicho": tema["nicho"], "guion_autor": guion.get("autor"), "gancho": guion["gancho"],
            "gancho_pantalla": guion["gancho_pantalla"], "primera_escena": guion["escenas"][0]["narracion"],
            "duracion": voz["duracion"], "voz": voz["proveedor"], "video": anim["video"],
            "escenas": [e["huella"] for e in anim["escenas"]], "miniatura": minis["ganadora"],
            "miniaturas_ranking": [{k: v[k] for k in ("version", "texto", "diseno", "puntuacion")} for v in minis["ranking"]],
            "prueba_miniaturas": {"estado": "en_curso", "finalistas": minis["finalistas"], "actual": 0,
                                  "inicio": None, "resultados": []},
            "datos_a_verificar": guion.get("datos_a_verificar", []), "demo": self.config.demo,
            **{k: pub[k] for k in ("video_id", "enlace", "publicar_en", "origen_hora")},
        }
        producciones = self.almacen.leer("producciones", [])
        producciones.append(produccion)
        self.almacen.guardar("producciones", producciones)
        (carpeta / "produccion.json").write_text(json.dumps(produccion, ensure_ascii=False, indent=2), encoding="utf-8")
        return produccion

    # ---------- jornada completa ----------
    def jornada(self, producir: bool = True) -> None:
        self.almacen.registrar("Oficina", "Empieza la jornada.")
        self.tendencias.trabajar()
        self.retencion.trabajar()
        self.guionista.revisar_avisos()
        self.miniaturas.rotar()
        if producir:
            for _ in range(self.config["studio"]["videos_por_dia"]):
                self.producir()
        self.almacen.registrar("Oficina", "Jornada terminada.", "ok")

    def vigilar(self) -> None:
        """Bucle continuo: tendencias, retención y miniaturas cada N horas; produce una vez al día."""
        cfg = self.config["vigilancia"]
        ultimo_dia = None
        while True:
            local = ahora().astimezone()
            toca = local.hour >= cfg["hora_produccion"] and ultimo_dia != local.date()
            try:
                self.jornada(producir=toca)
                if toca:
                    ultimo_dia = local.date()
            except Exception as e:  # la vigilancia no se detiene por un fallo puntual
                self.almacen.registrar("Oficina", f"Fallo en la jornada: {e}", "error")
            time.sleep(cfg["cada_horas"] * 3600)

    # ---------- estado para el panel ----------
    def estado(self) -> dict:
        bitacora = self.almacen.bitacora(400)
        equipo = []
        for cls in EQUIPO:
            mias = [b for b in bitacora if b["miembro"] == cls.nombre]
            equipo.append({"clave": cls.clave, "nombre": cls.nombre, "puesto": cls.puesto,
                           "ultima": mias[-1] if mias else None,
                           "pendientes": len(self.almacen.mensajes(cls.clave, solo_pendientes=True))})
        return {
            "demo": self.config.demo, "ahora": iso(), "canal": self.almacen.leer("canal", {}),
            "equipo": equipo, "tendencias": self.almacen.leer("tendencias", {}),
            "producciones": self.almacen.leer("producciones", [])[-20:][::-1],
            "lecciones": self.almacen.leer("lecciones_guion", [])[-10:][::-1],
            "buzon": self.almacen.mensajes()[-60:][::-1], "bitacora": bitacora[-80:][::-1],
            "escenas_usadas": len(self.almacen.leer("escenas_usadas", [])),
            "horas_audiencia": self.studio.horas_audiencia(),
        }
