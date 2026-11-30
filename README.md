# VIERNES

Asistente de voz en español para Windows. VIERNES acepta cualquier voz y no requiere inscripción: di “viernes” antes de una orden. La transcripción se procesa localmente con Vosk y no se guarda el audio. Puede responder preguntas sobre el sistema y las aplicaciones instaladas, además de consultar localmente los navegadores, su historial, marcadores y títulos de ventanas abiertas.

## Descarga

Descarga el código actual en ZIP desde la [rama principal de JARVIS](https://github.com/albertfonseca2507-del/JARVIS/archive/refs/heads/main.zip). Las versiones publicadas están en [releases](https://github.com/albertfonseca2507-del/JARVIS/releases). No se distribuye un instalador `.exe`; consulta la preparación para instalar y ejecutar el programa.

Sitio de descarga: [albertfonseca2507-del.github.io/JARVIS](https://albertfonseca2507-del.github.io/JARVIS/).

## Preparación

Usa Python de 64 bits y Windows PowerShell. La respuesta hablada usa el sintetizador integrado de Windows; si hay una voz española instalada, se selecciona automáticamente. Necesitas internet una vez para instalar las dependencias y descargar el modelo local de voz. Después, abre PowerShell en esta carpeta y ejecuta:

```powershell
py -m pip install -r requirements.txt
py jarvis.py --setup
py jarvis.py --install-startup
```

Ya no hace falta registrar una voz. `py jarvis.py --delete-profile` elimina cualquier perfil antiguo y desactiva el inicio automático. Si Windows no tiene una voz española instalada, la respuesta hablada usará su voz predeterminada.

VIERNES funciona sin internet para reconocer la voz, decir la hora y fecha, responder preguntas locales sobre el equipo y los navegadores, abrir aplicaciones, buscar y leer documentos Office localmente, guardar notas y recordatorios, y controlar funciones del equipo. Las preguntas generales requieren conexión: sin internet, VIERNES lo indica rápidamente y sus funciones locales siguen disponibles. Si hay conexión, las preguntas generales se consultan en DuckDuckGo y, si no hay una respuesta breve, se abren resultados de Google. Las búsquedas generales envían la pregunta hablada al servicio de búsqueda. Al preparar WhatsApp, el número y el texto elegidos se incluyen en un enlace de WhatsApp para abrir el chat; el mensaje solo se envía si tú lo confirmas allí. Los documentos, el historial y los datos del sistema no se envían a búsquedas web.

Después de instalar el inicio automático, VIERNES se abre cuando inicias sesión en Windows (no antes de iniciar sesión). También se puede iniciar manualmente con `py jarvis.py`.

## Órdenes disponibles

Di “VIERNES” seguido de una orden. También puedes decir “VIERNES”, esperar a que responda “Te escucho” y dar la orden enseguida:

- “hora”, “fecha” o “ayuda”
- “abre bloc de notas”, “abre calculadora”, “abre explorador”, “abre navegador”, “abre WhatsApp” o “abre Word/Excel/PowerPoint/Outlook/OneNote/Access”
- “busca [texto]”
- “busca documento [nombre]” y “lee documento [nombre]” para buscar y leer documentos Office localmente
- “agrega al documento [nombre] con el texto [contenido]”; VIERNES pregunta antes de guardar
- “importa historial de WhatsApp” para seleccionar la carpeta de exportaciones de chats `.txt`; no se lee ningún archivo hasta que pidas una búsqueda
- “busca en WhatsApp [palabra o frase]” para buscar localmente en esas exportaciones
- “prepara mensaje de WhatsApp para [teléfono con código de país] mensaje [texto]”; el mensaje queda preparado en WhatsApp, pero debes revisarlo y enviarlo tú
- “anota [texto]” para guardar una nota local; “lee notas” para oír las últimas
- “recuérdame [texto] en [n] minutos/horas”
- “lee recordatorios”
- “sube volumen”, “baja volumen”, “silencia”, “quita silencio”, “pausa música” o “siguiente canción”
- “apaga el equipo” o “reinicia el equipo”; después debes confirmar con otra orden reconocida

La búsqueda de documentos se hace bajo demanda en unidades locales accesibles; algunos directorios protegidos se omiten. Se pueden leer Word, Excel, PowerPoint, CSV y RTF. Access, OneNote y los datos de Outlook se pueden abrir en sus aplicaciones, pero VIERNES no lee su contenido. Los cambios en documentos compatibles requieren confirmación explícita. VIERNES no accede directamente a la cuenta ni a la base de WhatsApp: solo busca archivos `.txt` exportados manualmente en la carpeta que tú selecciones. La ruta local se guarda en la configuración; el contenido se lee únicamente cuando pides buscar, no se copia ni se envía a internet. Para la aplicación, puede preparar un mensaje para revisión y envío manual. Las aplicaciones que se pueden abrir están limitadas intencionalmente a una lista permitida. VIERNES no ejecuta instrucciones arbitrarias ni controla cualquier programa. Los recordatorios requieren que VIERNES siga abierto.

Para consultar un chat, expórtalo manualmente desde WhatsApp como archivo de texto `.txt`, guarda el archivo en el equipo y selecciona esa carpeta con “importa historial de WhatsApp”. La búsqueda revisa los archivos `.txt` de esa carpeta, no sus subcarpetas.

## Privacidad y límites

El micrófono se escucha mientras VIERNES está activo para detectar la palabra de activación. El audio se procesa localmente y se descarta después. No hay verificación de identidad: cualquier persona cercana que diga “viernes” puede usar las órdenes permitidas; el apagado y reinicio todavía requieren confirmación. VIERNES lee metadatos de historial, marcadores y títulos de pestañas visibles; no lee contraseñas ni cookies. Los documentos se buscan y leen solo cuando lo pides, y su contenido no se envía a internet. Si un navegador bloquea su historial mientras está abierto, cierra el navegador e inténtalo otra vez. Puedes cerrar VIERNES con Ctrl+C.
