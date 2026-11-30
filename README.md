# JARVIS

Asistente de voz en español para Windows. VIERNES acepta cualquier voz, sin inscripción ni verificación de identidad; di “viernes” antes de una orden. La transcripción se procesa localmente con Vosk y no se guarda el audio. La respuesta hablada utiliza `System.Speech` integrado en Windows.

## Configuración

En Windows PowerShell, desde esta carpeta:

```powershell
py -m pip install -r requirements.txt
py jarvis.py --setup
py jarvis.py
```

Puedes habilitar el inicio de sesión automático con `py jarvis.py --install-startup`.

El micrófono permanece activo mientras VIERNES se ejecuta. Cualquier persona cercana puede usar las órdenes permitidas al decir la palabra de activación; apagar o reiniciar todavía requiere confirmación.
