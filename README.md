# Oficina del canal de YouTube

Un equipo virtual de 7 integrantes que trabaja para tu canal: busca el nicho con más tendencia,
escribe, pone voz, anima, diseña miniaturas, sube los vídeos a la hora buena y vigila la retención.
Se ejecuta en tu ordenador (`127.0.0.1`), igual que Mega Motor.

| # | Integrante | Puesto | Qué hace |
|---|---|---|---|
| 1 | **Lucía** | Tendencias | Analiza los nichos candidatos con datos de YouTube y elige para el canal el que más tendencia tiene (o varios, si lo configuras). Por cada vídeo calcula cuántas veces hace la media de su canal: **si llega a 10x, manda una alarma** al panel, a Slack/Discord y a Telegram, y le pasa el tema al guionista. |
| 2 | **Mateo** | Guion | Escribe guiones originales con **el gancho en el primer segundo**: máximo 8 palabras, sin saludos, lo primero que se oye y que se lee. Aplica las lecciones que le llegan de Retención. |
| 3 | **Sara** | Voz y audio | Locución por escenas (ElevenLabs, OpenAI o espeak), quita el silencio inicial para que el gancho suene al instante, normaliza a −14 LUFS y mezcla la música si se la das. |
| 4 | **Leo** | Animación | Monta el vídeo escena a escena. Cada escena combina paleta, fondo, movimiento de cámara, partículas, animación de texto y composición, y esa combinación **no se repite nunca** en todo el historial del canal. Con Pexels, ningún clip se usa dos veces. |
| 5 | **Vera** | Miniaturas | Crea **10 versiones**, puntúa cada una (legibilidad en el móvil, contraste, tamaño del texto, color, foco y, si hay Claude, una estimación de CTR con visión) y se queda con la ganadora. Después de publicar, rota las 3 finalistas y deja la que más vistas por hora consigue. |
| 6 | **Hugo** | Studio | Sube el vídeo con título, descripción, etiquetas y miniatura, **programado a la hora en que tu audiencia está conectada**, y marca el contenido como sintético. |
| 7 | **Nora** | Retención | Lee la curva de retención de cada vídeo. **Si en el segundo 3 queda menos del 70 % de la audiencia, avisa al guionista**, que analiza el gancho, saca una lección y la aplica en los siguientes guiones. |

Los integrantes se comunican por un buzón interno que puedes ver en el panel.

## Probarlo en 2 minutos (modo demo)

El modo demo simula YouTube: no hace falta ninguna cuenta ni clave, y todos los datos que ves son inventados.

```bash
# Requisitos: Python 3.10+ y ffmpeg (https://ffmpeg.org/download.html)
pip install -r requirements.txt

python -m oficina --demo tendencias        # Lucía elige el nicho y da alarmas 10x
python -m oficina --demo canal             # nombre, descripción, avatar y banner del canal
python -m oficina --demo --rapido producir # un vídeo completo (borrador a 540 px)
python -m oficina --demo retencion         # Nora revisa la retención y avisa al guionista
python -m oficina --demo panel             # abre la oficina en http://127.0.0.1:8765
```

Todo lo generado queda en `salida/` (vídeos, miniaturas, kit del canal) y la memoria de la oficina en `datos/`.

## Órdenes

| Orden | Qué hace |
|---|---|
| `tendencias [--elegir-nicho]` | Ranking de nichos, nicho del canal y alarmas 10x |
| `canal` | Kit del canal para el nicho elegido: nombres, descripción, palabras clave, avatar y banner |
| `producir [--tema "…"]` | Guion → voz → animación → 10 miniaturas → subida programada |
| `retencion` | Revisa la retención y avisa al guionista |
| `avisos` | El guionista atiende los avisos y aprende de ellos |
| `miniaturas [--forzar]` | Avanza la prueba real de miniaturas |
| `jornada` | Todo lo anterior en orden |
| `vigilar` | Jornada cada 6 horas y un vídeo al día (déjalo corriendo) |
| `panel` | Panel de la oficina con botones para cada tarea |
| `estado` | Resumen en la terminal |

Opciones globales: `--demo` (YouTube simulado) y `--rapido` (render a 540 px y 24 fps para borradores).

## Pasar a real

### 1. Crear el canal (esto lo haces tú)

Crear un canal requiere tu cuenta de Google y, para miniaturas personalizadas, verificarlo con tu teléfono.
`python -m oficina canal` te deja en `salida/canal/` el nombre recomendado, la descripción, el avatar,
el banner y un `PASOS.md` con lo que tienes que hacer en YouTube.

### 2. Conectar YouTube

1. En [Google Cloud Console](https://console.cloud.google.com/) crea un proyecto y activa
   **YouTube Data API v3** y **YouTube Analytics API**.
2. Pantalla de consentimiento OAuth: tipo «Externo» y añade tu cuenta como usuario de prueba.
3. Credenciales → «ID de cliente OAuth» → tipo **Aplicación de escritorio**. Descarga el JSON como
   `secretos/client_secret.json`.
4. La primera orden real abre el navegador para autorizar tu canal. El token queda en `secretos/`.

Ten en cuenta:

- **Los proyectos nuevos y sin verificar suben los vídeos como privados.** Para publicar en público por la API,
  Google exige pasar la auditoría de la API de YouTube y verificar la app OAuth. Para esa verificación necesitas
  una política de privacidad que cubra los datos de YouTube (la de `privacidad.html` ahora mismo solo habla de TikTok).
- Cuota diaria por defecto: 10 000 unidades. Una pasada de Tendencias con 10 nichos gasta unas 1 500 (cada búsqueda
  cuesta 100; la media de cada canal se guarda 24 h para ahorrar cuota). Por eso `vigilar` revisa cada 6 horas.
- La API no da las horas en que tu audiencia está conectada. Hasta que las copies de YouTube Studio
  (Estadísticas → Audiencia) a `config.json` → `studio.horas_audiencia`, Hugo usa las horas a las que publicaron
  los vídeos que mejor funcionan del nicho.
- La curva de retención tarda unas 48 horas en aparecer; Nora revisa cada vídeo entre las 48 h y los 7 días.

### 3. Claude para guiones y miniaturas

Ejecuta `ant auth login` (o define `ANTHROPIC_API_KEY` en `.env`). Sin credenciales, el guionista usa plantillas
genéricas: sirven para probar el flujo, no para publicar. La oficina usa el modelo `claude-opus-5-5` con
respuestas en JSON validadas por esquema, y tiene activado el modelo de respaldo automático de la API
(`fallbacks: "default"`), que reintenta con otro modelo si una petición es rechazada. Si no lo quieres,
quítalo en `oficina/servicios/claude.py`.

### 4. Voz, clips y alarmas

Copia `.env.ejemplo` como `.env` y rellena lo que uses:

- **Voz**: `ELEVENLABS_API_KEY` u `OPENAI_API_KEY`. También vale `espeak-ng` instalado en local (voz robótica).
- **Clips de stock**: `PEXELS_API_KEY` y `"animacion": {"fondos": "pexels"}` en `config.json`.
- **Alarmas**: `ALARMA_WEBHOOK_URL` (webhook de Slack o Discord) y/o `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`.

### 5. Configuración

Copia `config.ejemplo.json` como `config.json`. Lo más útil:

| Clave | Por defecto | Para qué |
|---|---|---|
| `nichos_candidatos` | 10 nichos | Lo que vigila Tendencias |
| `tendencias.factor_alarma` | `10` | Alarma cuando un vídeo hace N veces la media de su canal |
| `tendencias.nichos_a_trabajar` | `1` | Cuántos nichos ganadores trabaja el canal |
| `canal.formato` | `short` | `short` (vertical) o `largo` (horizontal) |
| `guion.max_palabras_gancho` | `8` | Lo que cabe en el primer segundo |
| `studio.horas_audiencia` | `[]` | Horas pico de tu audiencia, p. ej. `[19, 21]` |
| `retencion.segundo_critico` / `umbral` | `3` / `0.70` | Cuándo avisar al guionista |
| `miniaturas.horas_por_variante` | `24` | Duración de cada turno en la prueba real |

## Límites que conviene conocer

- **La puntuación de miniaturas es una predicción.** La prueba real compara vistas por hora con cada finalista,
  lo que también depende del día y de la hora. Para un A/B exacto usa «Probar y comparar» de YouTube Studio
  con las 3 finalistas que deja Vera.
- **Revisa cada guion antes de publicar.** El guionista lista en `datos_a_verificar` los datos que conviene comprobar.
  YouTube no monetiza el contenido repetitivo o producido en masa sin aporte propio, así que conviene que cada
  vídeo tenga tu revisión y tu enfoque.
- El modo demo inventa nichos, vistas y retención: sirve para ver la oficina funcionando, no para decidir.

## Pruebas

```bash
python -m unittest discover -s tests -t . -v
```
