"""Uso: python -m oficina [--demo] <orden>

Órdenes:
  tendencias          Lucía revisa los nichos, elige el de más tendencia y da alarmas 10x
  canal               Kit del canal (nombre, descripción, avatar, banner) para el nicho elegido
  producir            Guion → voz → animación → 10 miniaturas → subida programada
  retencion           Nora revisa la retención y avisa al guionista si se van en el segundo 3
  avisos              Mateo atiende los avisos de Retención y aprende de ellos
  miniaturas          Vera rota las miniaturas finalistas y deja la que más vistas atrae
  jornada             Todo lo anterior en orden (una vez)
  vigilar             Jornada cada N horas, produciendo una vez al día
  panel               Abre el panel de la oficina en http://127.0.0.1:8765
  estado              Resumen en la terminal
"""
from __future__ import annotations

import argparse
import json
import sys

from . import config as cfg
from .oficina import Oficina


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m oficina", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true", help="YouTube simulado: funciona sin cuentas ni claves")
    ap.add_argument("--rapido", action="store_true", help="render a 540 px y 24 fps (borradores)")
    sub = ap.add_subparsers(dest="orden", required=True)
    t = sub.add_parser("tendencias")
    t.add_argument("--elegir-nicho", action="store_true", help="vuelve a elegir el nicho del canal")
    sub.add_parser("canal")
    p = sub.add_parser("producir")
    p.add_argument("--tema", help="tema concreto en lugar del que proponga Tendencias")
    sub.add_parser("retencion")
    sub.add_parser("avisos")
    m = sub.add_parser("miniaturas")
    m.add_argument("--forzar", action="store_true", help="no espera las horas por variante")
    sub.add_parser("jornada")
    sub.add_parser("vigilar")
    pa = sub.add_parser("panel")
    pa.add_argument("--puerto", type=int, default=8765)
    sub.add_parser("estado")
    a = ap.parse_args(argv)

    extra = None
    if a.rapido:
        conf = cfg.cargar()
        vertical = conf["canal"]["formato"] == "short"
        extra = {"animacion": {"ancho": 540 if vertical else 960, "alto": 960 if vertical else 540, "fps": 24}}
    oficina = Oficina(cfg.cargar(demo=a.demo, extra=extra))
    if oficina.config.demo:
        print("· MODO DEMO: YouTube simulado, los datos no son reales.\n")

    if a.orden == "tendencias":
        if a.elegir_nicho:
            oficina.tendencias.elegir_nicho_de_nuevo()
        oficina.tendencias.trabajar()
    elif a.orden == "canal":
        from .canal import crear_kit
        kit = crear_kit(oficina.config, oficina.almacen)
        print(json.dumps(kit, ensure_ascii=False, indent=2))
    elif a.orden == "producir":
        prod = oficina.producir(a.tema)
        print(f"\nVídeo: {prod['video']}\nMiniatura: {prod['miniatura']}\nEnlace: {prod['enlace']}")
    elif a.orden == "retencion":
        oficina.retencion.trabajar()
    elif a.orden == "avisos":
        n = oficina.guionista.revisar_avisos()
        print(f"Avisos atendidos: {n}")
    elif a.orden == "miniaturas":
        oficina.miniaturas.rotar(forzar=a.forzar)
    elif a.orden == "jornada":
        oficina.jornada()
    elif a.orden == "vigilar":
        oficina.vigilar()
    elif a.orden == "panel":
        from .panel.servidor import servir
        servir(oficina, a.puerto)
    elif a.orden == "estado":
        e = oficina.estado()
        print(f"Nicho del canal: {', '.join(e['canal'].get('nichos', [])) or '(sin elegir)'}")
        for m in e["equipo"]:
            u = m["ultima"]
            actividad = f"· {u['texto']}" if u else "· sin actividad"
            pendientes = f"  [{m['pendientes']} pendientes]" if m["pendientes"] else ""
            print(f"  {m['puesto']:<13} {m['nombre']:<6} {actividad}{pendientes}")
        print(f"Producciones: {len(e['producciones'])} · Escenas únicas usadas: {e['escenas_usadas']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
