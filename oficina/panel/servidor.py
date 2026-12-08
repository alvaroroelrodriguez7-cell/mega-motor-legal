"""Panel de la oficina: servidor local (solo 127.0.0.1) con el estado del equipo y botones de acción."""
from __future__ import annotations

import json
import mimetypes
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HTML = Path(__file__).with_name("panel.html")


def servir(oficina, puerto: int = 8765) -> None:
    trabajo = {"accion": None, "error": None}
    cerrojo = threading.Lock()
    acciones = {
        "tendencias": oficina.tendencias.trabajar,
        "producir": oficina.producir,
        "retencion": oficina.retencion.trabajar,
        "avisos": oficina.guionista.revisar_avisos,
        "miniaturas": lambda: oficina.miniaturas.rotar(forzar=oficina.config.demo),
        "jornada": oficina.jornada,
    }

    def lanzar(nombre: str) -> bool:
        if not cerrojo.acquire(blocking=False):
            return False
        trabajo.update(accion=nombre, error=None)

        def correr():
            try:
                acciones[nombre]()
            except Exception as e:
                trabajo["error"] = f"{nombre}: {e}"
                oficina.almacen.registrar("Oficina", f"Error en «{nombre}»: {e}", "error")
                traceback.print_exc()
            finally:
                trabajo["accion"] = None
                cerrojo.release()

        threading.Thread(target=correr, daemon=True).start()
        return True

    raiz_salida = oficina.config.dir_salida.resolve()

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _responder(self, codigo: int, cuerpo: bytes, tipo: str) -> None:
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(cuerpo)

        def _json(self, datos, codigo: int = 200) -> None:
            self._responder(codigo, json.dumps(datos, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                self._responder(200, HTML.read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/api/estado":
                self._json({**oficina.estado(), "trabajo": trabajo})
            elif url.path == "/archivo":
                # Solo sirve archivos generados dentro de salida/.
                ruta = Path(parse_qs(url.query).get("ruta", [""])[0]).resolve()
                if raiz_salida not in ruta.parents or not ruta.is_file():
                    return self._json({"error": "no encontrado"}, 404)
                tipo = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
                self._responder(200, ruta.read_bytes(), tipo)
            else:
                self._json({"error": "no encontrado"}, 404)

        def do_POST(self):
            if urlparse(self.path).path != "/api/accion":
                return self._json({"error": "no encontrado"}, 404)
            largo = int(self.headers.get("Content-Length", 0))
            nombre = json.loads(self.rfile.read(largo) or b"{}").get("accion")
            if nombre not in acciones:
                return self._json({"error": "acción desconocida"}, 400)
            if not lanzar(nombre):
                return self._json({"error": f"El equipo está ocupado con «{trabajo['accion']}»"}, 409)
            self._json({"ok": True})

    servidor = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    url = f"http://127.0.0.1:{puerto}"
    print(f"Panel de la oficina en {url}  (Ctrl+C para cerrar)")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
