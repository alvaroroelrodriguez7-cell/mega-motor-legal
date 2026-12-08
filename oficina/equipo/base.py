"""Clase común a todos los integrantes de la oficina."""
from __future__ import annotations

from ..almacen import Almacen
from ..config import Config


class Integrante:
    clave = ""       # identificador del puesto (buzón)
    nombre = ""      # nombre del integrante
    puesto = ""      # descripción corta para el panel

    def __init__(self, config: Config, almacen: Almacen):
        self.config = config
        self.almacen = almacen

    def log(self, texto: str, nivel: str = "info") -> None:
        self.almacen.registrar(self.nombre, texto, nivel)

    def avisar(self, para: str, asunto: str, cuerpo: str = "", datos: dict | None = None,
               prioridad: str = "normal") -> None:
        self.almacen.enviar(self.clave, para, asunto, cuerpo, datos, prioridad)

    def pendientes(self) -> list[dict]:
        return self.almacen.mensajes(self.clave, solo_pendientes=True)
