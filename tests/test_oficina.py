"""Pruebas de la oficina en modo demo (sin cuentas ni claves). Ejecuta: python -m unittest -v"""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ["OFICINA_SIN_IA"] = "1"  # las pruebas nunca llaman a APIs de pago

from oficina import config as cfg
from oficina.oficina import Oficina
from oficina.servicios.claude import Claude

PEQUENO = {"animacion": {"ancho": 180, "alto": 320, "fps": 8}, "guion": {"escenas": 4}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.oficina = Oficina(cfg.cargar(raiz=Path(self.tmp.name), demo=True, extra=PEQUENO))

    def tearDown(self):
        self.tmp.cleanup()


class TestFlujoCompleto(Base):
    def test_jornada_demo_de_punta_a_punta(self):
        of = self.oficina
        informe = of.tendencias.trabajar()
        self.assertTrue(informe["ranking"])
        canal = of.almacen.leer("canal")
        self.assertEqual(canal["nichos"], [informe["ranking"][0]["nicho"]], "el canal debe tomar el nicho con más tendencia")

        p1 = of.producir()
        p2 = of.producir()
        for p in (p1, p2):
            self.assertTrue(Path(p["video"]).exists())
            self.assertEqual(len(list(Path(p["carpeta"], "miniaturas").glob("version_*.png"))), 10)
            self.assertTrue(p["video_id"].startswith("demo-"))
        todas = p1["escenas"] + p2["escenas"]
        self.assertEqual(len(todas), len(set(todas)), "ninguna escena puede repetirse")
        self.assertNotEqual(p1["publicar_en"], p2["publicar_en"])

        of.retencion.trabajar()
        of.guionista.revisar_avisos()
        of.miniaturas.rotar(forzar=True)
        of.miniaturas.rotar(forzar=True)
        prods = of.almacen.leer("producciones")
        self.assertTrue(all(p["prueba_miniaturas"]["resultados"] for p in prods))
        self.assertTrue(all("retencion" in p for p in prods))
        estado = of.estado()
        self.assertEqual(len(estado["equipo"]), 7)


class TestTendencias(Base):
    def test_alarma_10x(self):
        of = self.oficina
        of.tendencias.trabajar()
        alarmas = [m for m in of.almacen.mensajes("jefatura") if m["prioridad"] == "alarma"]
        enviadas = of.almacen.leer("alarmas_enviadas", [])
        self.assertEqual(len(alarmas), len(enviadas))
        for r in of.almacen.leer("tendencias")["ranking"]:
            for v in r["videos"]:
                if (v["multiplo"] or 0) >= 10:
                    self.assertIn(v["id"], enviadas)
        # una segunda pasada no repite alarmas de los mismos vídeos
        antes = len(alarmas)
        of.tendencias.trabajar()
        despues = [m for m in of.almacen.mensajes("jefatura") if m["prioridad"] == "alarma"]
        self.assertEqual(len(despues), antes)


class TestGuion(Base):
    def test_gancho_en_el_primer_segundo(self):
        g = {"gancho": "Hola a todos, hoy os traigo algo increíble que casi nadie sabe sobre este misterio",
             "escenas": [{"narracion": "Empezamos."}]}
        r = self.oficina.guionista._asegurar_gancho(g)
        self.assertFalse(r["gancho"].lower().startswith("hola"))
        self.assertLessEqual(len(r["gancho"].split()), self.oficina.config["guion"]["max_palabras_gancho"])
        self.assertTrue(r["escenas"][0]["narracion"].startswith(r["gancho"]))


class TestAnimacion(Base):
    def test_escenas_unicas_en_muchos_videos(self):
        an = self.oficina.animacion
        huellas = []
        for i in range(60):
            estilos = an.elegir_estilos(8, f"video-{i}")
            an._registrar(estilos)
            huellas += [e["huella"] for e in estilos]
        self.assertEqual(len(huellas), len(set(huellas)))


class TestRetencion(Base):
    def _produccion(self):
        return {"id": "x", "creado": (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(),
                "video_id": "VID", "titulo": "Prueba", "gancho": "Esto no debería existir",
                "primera_escena": "Esto no debería existir. Y sin embargo…", "duracion": 40}

    def _curva(self, al_3s):
        return [(k / 100, 1 - (1 - al_3s) * min(k / 7.5, 1), 0.5) for k in range(101)]

    def test_avisa_al_guionista_si_se_van_en_el_segundo_3(self):
        of = self.oficina
        of.almacen.guardar("producciones", [self._produccion()])
        falso = SimpleNamespace(curva_retencion=lambda v, p: self._curva(0.45))
        with mock.patch("oficina.servicios.youtube.crear", return_value=falso):
            of.retencion.trabajar()
        avisos = of.almacen.mensajes("guion", solo_pendientes=True)
        self.assertEqual(len(avisos), 1)
        self.assertLess(avisos[0]["datos"]["retencion_critica"], 0.7)
        self.assertEqual(of.guionista.revisar_avisos(), 1)
        self.assertTrue(of.almacen.leer("lecciones_guion"))
        self.assertEqual(len(of.almacen.mensajes("retencion", solo_pendientes=True)), 1)

    def test_no_avisa_si_retienen(self):
        of = self.oficina
        of.almacen.guardar("producciones", [self._produccion()])
        falso = SimpleNamespace(curva_retencion=lambda v, p: self._curva(0.9))
        with mock.patch("oficina.servicios.youtube.crear", return_value=falso):
            of.retencion.trabajar()
        self.assertEqual(of.almacen.mensajes("guion"), [])


class TestStudio(Base):
    def test_publica_a_la_hora_de_la_audiencia(self):
        of = self.oficina
        of.config["studio"]["horas_audiencia"] = [19]
        momento, origen = of.studio.hora_publicacion()
        self.assertEqual(momento.hour, 19)
        self.assertGreater(momento, datetime.now(timezone.utc))
        self.assertIn("audiencia", origen)


class TestClaude(unittest.TestCase):
    def test_peticion_con_salida_estructurada(self):
        c = Claude("claude-opus-5-5")
        respuesta = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text='{"a": 1}')])
        falso = mock.MagicMock()
        falso.beta.messages.create.return_value = respuesta
        c._cliente = falso
        esquema = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"],
                   "additionalProperties": False}
        self.assertEqual(c.json("sis", "hola", esquema), {"a": 1})
        kw = falso.beta.messages.create.call_args.kwargs
        self.assertEqual(kw["model"], "claude-opus-5-5")
        self.assertEqual(kw["output_config"]["format"]["schema"], esquema)
        self.assertEqual(kw["fallbacks"], "default")


if __name__ == "__main__":
    unittest.main()
