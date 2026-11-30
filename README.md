# JARVIS / VIERNES

Asistente de voz en español para Windows. VIERNES acepta cualquier voz y no requiere inscripción: di “viernes” antes de una orden. La transcripción se procesa localmente con Vosk y no se guarda el audio. Puede responder preguntas sobre el sistema y las aplicaciones instaladas, además de consultar localmente los navegadores, su historial, marcadores y títulos de ventanas abiertas.

## Descarga

Descarga el código fuente en ZIP desde las [releases de JARVIS](https://github.com/albertfonseca2507-del/JARVIS/releases/latest). No se distribuye un instalador `.exe`; consulta la preparación para instalar y ejecutar el programa.

## Preparación

Usa Python de 64 bits y Windows PowerShell. La respuesta hablada usa el sintetizador integrado de Windows; si hay una voz española instalada, se selecciona automáticamente. Necesitas internet una vez para instalar las dependencias y descargar el modelo local de voz. Después, abre PowerShell en esta carpeta y ejecuta:

```powershell
py -m pip install -r requirements.txt
py jarvis.py --setup
py jarvis.py --install-startup
```

Ya no hace falta registrar una voz. `py jarvis.py --delete-profile` elimina cualquier perfil antiguo y desactiva el inicio automático. Si Windows no tiene una voz española instalada, la respuesta hablada usará su voz predeterminada.

VIERNES funciona sin internet para reconocer la voz, decir la hora y fecha, responder preguntas locales sobre el equipo y los navegadores, abrir aplicaciones, guardar notas y recordatorios, y controlar funciones del equipo. Las preguntas generales requieren conexión: sin internet, VIERNES lo indica rápidamente y sus funciones locales siguen disponibles. Si hay conexión, las preguntas generales se consultan en DuckDuckGo y, si no hay una respuesta breve, se abren resultados de Google. Solo se envía la pregunta hablada, nunca los archivos, el historial ni los datos del sistema.

Después de instalar el inicio automático, VIERNES se abre cuando inicias sesión en Windows (no antes de iniciar sesión). También se puede iniciar manualmente con `py jarvis.py`.

## Órdenes disponibles

Di “VIERNES” seguido de una orden. También puedes decir “VIERNES”, esperar a que responda “Te escucho” y dar la orden enseguida:

- “hora”, “fecha” o “ayuda”
- “abre bloc de notas”, “abre calculadora”, “abre explorador”, “abre navegador” o “abre YouTube”
- “busca [texto]”
- “anota [texto]” para guardar una nota local; “lee notas” para oír las últimas
- “recuérdame [texto] en [n] minutos/horas”
- “lee recordatorios”
- “sube volumen”, “baja volumen”, “silencia”, “quita silencio”, “pausa música” o “siguiente canción”
- “apaga el equipo” o “reinicia el equipo”; después debes confirmar con otra orden reconocida

Las aplicaciones que se pueden abrir están limitadas intencionalmente a una lista permitida. VIERNES no ejecuta instrucciones arbitrarias ni controla cualquier programa. Los recordatorios requieren que VIERNES siga abierto.

## Privacidad y límites

El micrófono se escucha mientras VIERNES está activo para detectar la palabra de activación. El audio se procesa localmente y se descarta después. No hay verificación de identidad: cualquier persona cercana que diga “viernes” puede usar las órdenes permitidas; el apagado y reinicio todavía requieren confirmación. VIERNES lee metadatos de historial, marcadores y títulos de pestañas visibles; no lee contraseñas ni cookies. Si un navegador bloquea su historial mientras está abierto, cierra el navegador e inténtalo otra vez. Solo envía a internet las preguntas generales, nunca la información local. Puedes cerrar VIERNES con Ctrl+C.
