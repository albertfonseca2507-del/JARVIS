"""VIERNES: asistente de voz local para Windows."""

import argparse
import base64
import ctypes
import json
import math
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from queue import Full, Queue
from threading import Event
from time import monotonic

from device_knowledge import answer_local_question, answer_web_question, is_local_question
from office_integration import (
    append_to_office_document,
    find_office_documents,
    is_editable_office_document,
    is_office_request,
    is_whatsapp_question,
    office_app_name,
    office_document_query,
    open_office_app,
    open_whatsapp,
    read_office_document,
    whatsapp_chat_url,
)
from whatsapp_history import (
    load_export_directory,
    save_export_directory,
    search_exported_messages,
)


APP_NAME = "VIERNES"
SAMPLE_RATE = 16000
LIVE_AUDIO_CHUNK_SECONDS = 0.1
SPEECH_END_SILENCE_CHUNKS = 3
SPEECH_PREROLL_CHUNKS = 2
MAX_SPEECH_CHUNKS = 120
MICROPHONE_QUEUE_CHUNKS = 100
VOICE_ACTIVITY_THRESHOLD = 0.005
WAKE_WORD = "viernes"
WAKE_WINDOW_SECONDS = 25
VOSK_MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip"
VOSK_MODEL_NAME = "vosk-model-small-es-0.42"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WHATSAPP_HISTORY_IMPORT_COMMANDS = {
    "importa historial de whatsapp",
    "importar historial de whatsapp",
    "selecciona exportaciones de whatsapp",
    "seleccionar exportaciones de whatsapp",
}
WHATSAPP_HISTORY_SEARCH_PREFIXES = (
    "busca en whatsapp ",
    "buscar en whatsapp ",
    "busca mensajes de whatsapp ",
)


def extract_wake_command(text):
    normalized = " ".join(text.strip().lower().split())
    match = re.match(rf"^(?:oye[\s,]+)?{re.escape(WAKE_WORD)}\b", normalized)
    if not match:
        return None
    return normalized[match.end():].strip(" ,.!¡¿?")


def is_exit_command(command):
    normalized = " ".join(command.strip().lower().split()).strip(" ,.!¡¿?")
    return normalized in {
        "salir",
        "cerrar el asistente",
        "cierra el asistente",
        "detener el asistente",
        "detener asistente",
        "terminar el asistente",
        "terminar asistente",
        "cierra viernes",
        "cerrar viernes",
        "cancela el programa jarvis",
        "cierra el programa jarvis",
        "cerrar el programa jarvis",
        "cancela el programa viernes",
    }


def parse_whatsapp_message(command):
    match = re.match(
        r"^(?:prepara|abre)\s+(?:un\s+)?(?:(?:mensaje)\s+de\s+)?whatsapp\s+"
        r"(?:para|a)\s+(.+?)\s+(?:mensaje|que diga)\s+(.+)$",
        command,
    )
    return match.groups() if match else None


def data_directory():
    root = os.environ.get("LOCALAPPDATA")
    return Path(root) / "VIERNES" if root else Path.home() / "AppData" / "Local" / "VIERNES"


def model_directory():
    return data_directory() / "models"


def profile_path():
    return data_directory() / "voice_profile.json"


def reminders_path():
    return data_directory() / "reminders.json"


def require_dependencies():
    try:
        import numpy
        import sounddevice
        from vosk import Model, KaldiRecognizer
    except ImportError as error:
        raise SystemExit(
            f"Falta una dependencia ({error}). Instálalas con: "
            f'"{sys.executable}" -m pip install -r requirements.txt'
        ) from error
    return numpy, sounddevice, Model, KaldiRecognizer


def download_vosk_model():
    models = model_directory()
    models.mkdir(parents=True, exist_ok=True)
    target = models / VOSK_MODEL_NAME
    if (target / "conf").is_dir():
        return target

    archive_path = models / f"{VOSK_MODEL_NAME}.zip"
    print("Descargando el modelo local de español de Vosk...")
    try:
        urllib.request.urlretrieve(VOSK_MODEL_URL, archive_path)
    except (urllib.error.URLError, TimeoutError) as error:
        raise SystemExit(
            "La primera instalación necesita internet para descargar el modelo de voz. "
            "Después, VIERNES reconoce la voz sin conexión."
        ) from error

    with zipfile.ZipFile(archive_path) as archive:
        root = models.resolve()
        for member in archive.infolist():
            resolved = (models / member.filename).resolve()
            if resolved != root and root not in resolved.parents:
                raise ValueError("El archivo del modelo contiene una ruta no permitida.")
        archive.extractall(models)
    archive_path.unlink()
    if not (target / "conf").is_dir():
        raise RuntimeError("La descarga no contiene un modelo Vosk válido.")
    return target


def microphone_chunks(audio_queue, on_chunk=None, overflow_warning=None):
    while True:
        if on_chunk:
            on_chunk()
        audio = audio_queue.get()
        if overflow_warning:
            overflow_warning.clear()
        yield audio


def speech_utterances(chunks):
    pre_roll = deque(maxlen=SPEECH_PREROLL_CHUNKS)
    utterance = []
    silence_chunks = 0
    speech_started = False
    for chunk in chunks:
        if len(chunk) == 0:
            continue
        level = math.sqrt(sum(float(sample) ** 2 for sample in chunk) / len(chunk))
        if not speech_started:
            pre_roll.append(chunk)
            if level <= VOICE_ACTIVITY_THRESHOLD:
                continue
            utterance = list(pre_roll)
            speech_started = True
        else:
            utterance.append(chunk)
            silence_chunks = silence_chunks + 1 if level <= VOICE_ACTIVITY_THRESHOLD else 0

        if silence_chunks >= SPEECH_END_SILENCE_CHUNKS or len(utterance) >= MAX_SPEECH_CHUNKS:
            yield utterance
            pre_roll.clear()
            utterance = []
            silence_chunks = 0
            speech_started = False

    if utterance:
        yield utterance


def speech_segment(audio, numpy):
    frame_length = int(SAMPLE_RATE * 0.03)
    if audio.size < frame_length:
        return audio
    usable = audio[: audio.size - audio.size % frame_length]
    frames = usable.reshape(-1, frame_length)
    levels = numpy.sqrt(numpy.mean(frames * frames, axis=1))
    active = numpy.flatnonzero(levels > 0.005)
    if active.size == 0:
        return numpy.array([], dtype="float32")
    start = max(0, int(active[0]) - 8) * frame_length
    end = min(audio.size, (int(active[-1]) + 9) * frame_length)
    return audio[start:end]


def install_startup():
    import winreg

    if sys.platform != "win32":
        raise SystemExit("El inicio automático solo está configurado para Windows.")
    if not (model_directory() / VOSK_MODEL_NAME / "conf").is_dir():
        raise SystemExit('Descarga primero los modelos con: "python jarvis.py --setup"')
    executable = Path(sys.executable).with_name("pythonw.exe")
    if not executable.exists():
        executable = Path(sys.executable)
    command = f'"{executable}" "{Path(__file__).resolve()}"'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
    print("VIERNES se iniciará al entrar en tu cuenta de Windows.")


def uninstall_startup():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, APP_NAME)
    except FileNotFoundError:
        pass
    print("Se quitó VIERNES del inicio automático.")


class Viernes:
    def __init__(self):
        (
            self.numpy,
            self.sounddevice,
            Model,
            self.KaldiRecognizer,
        ) = require_dependencies()
        model_path = model_directory() / VOSK_MODEL_NAME
        if not (model_path / "conf").is_dir():
            raise SystemExit('Falta el modelo de español. Ejecuta primero: "python jarvis.py --setup"')
        self.stt_model = Model(str(model_path))
        self.speaking = Event()
        self.pending_power_action = None
        self.pending_office_edit = None
        self.wake_until = 0.0
        self.running = True
        self.reminders = self.load_reminders()

    def say(self, text):
        print(f"{APP_NAME}: {text}")
        self.speaking.set()
        try:
            encoded_text = base64.b64encode(text.encode("utf-8")).decode("ascii")
            script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synthesizer = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice = $synthesizer.GetInstalledVoices() |
        Where-Object { $_.VoiceInfo.Culture.Name -like 'es-*' } |
        Select-Object -First 1
    if ($null -ne $voice) {
        $synthesizer.SelectVoice($voice.VoiceInfo.Name)
    }
    $synthesizer.Volume = 100
    $text = [System.Text.Encoding]::UTF8.GetString(
        [Convert]::FromBase64String([Console]::In.ReadToEnd().Trim())
    )
    $synthesizer.Speak($text)
}
finally {
    $synthesizer.Dispose()
}
"""
            subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    script,
                ],
                input=encoded_text,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="ascii",
                check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except FileNotFoundError as error:
            raise RuntimeError("No se encontró PowerShell para reproducir la respuesta de VIERNES.") from error
        except subprocess.CalledProcessError as error:
            detail = (error.stderr or "").strip() or f"código {error.returncode}"
            raise RuntimeError(f"No se pudo reproducir la respuesta de VIERNES: {detail}") from error
        finally:
            self.speaking.clear()

    def load_reminders(self):
        try:
            reminders = json.loads(reminders_path().read_text(encoding="utf-8"))
            if not isinstance(reminders, list):
                raise ValueError("El archivo de recordatorios no es una lista.")
            return reminders
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            print(f"No se pudieron cargar los recordatorios: {error}")
            return []

    def save_reminders(self):
        destination = reminders_path()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(self.reminders, ensure_ascii=False, indent=2), encoding="utf-8")

    def check_reminders(self):
        now = datetime.now()
        due = [item for item in self.reminders if datetime.fromisoformat(item["due"]) <= now]
        if not due:
            return
        for item in due:
            self.say(f"Recordatorio: {item['text']}")
        self.reminders = [item for item in self.reminders if item not in due]
        self.save_reminders()

    def transcribe(self, audio):
        pcm = (self.numpy.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        recognizer = self.KaldiRecognizer(self.stt_model, SAMPLE_RATE)
        recognizer.AcceptWaveform(pcm)
        result = json.loads(recognizer.FinalResult())
        return result.get("text", "").strip().lower()

    def process_audio(self, audio):
        segment = speech_segment(audio, self.numpy)
        if segment.size < SAMPLE_RATE:
            return
        text = self.transcribe(segment)
        if not text:
            if monotonic() <= self.wake_until:
                print("No se reconoció la orden; repítela.")
                self.say("No entendí la orden. Repítela.")
                self.wake_until = monotonic() + WAKE_WINDOW_SECONDS
            return
        command_after_wake = extract_wake_command(text)
        has_wake_word = command_after_wake is not None
        if not has_wake_word and monotonic() > self.wake_until:
            return
        print(f"Transcripción reconocida: {text}")
        if has_wake_word:
            self.wake_until = monotonic() + WAKE_WINDOW_SECONDS
        command = command_after_wake if has_wake_word else text
        if command:
            self.execute(command)
            self.wake_until = 0.0
        elif has_wake_word:
            self.say("Te escucho.")
            self.wake_until = monotonic() + WAKE_WINDOW_SECONDS

    def execute(self, command):
        if is_exit_command(command):
            self.pending_power_action = None
            self.pending_office_edit = None
            self.wake_until = 0.0
            self.running = False
            self.say("Cerrando VIERNES. Hasta luego.")
            return

        if getattr(self, "pending_office_edit", None):
            if command in ("confirmar", "confirmar edicion", "confirmar edición", "si", "sí"):
                path, text = self.pending_office_edit
                self.pending_office_edit = None
                try:
                    filename = append_to_office_document(path, text)
                except (OSError, RuntimeError, ValueError) as error:
                    self.say(f"No pude guardar el cambio: {error}")
                else:
                    self.say(f"Actualicé {filename}.")
                return
            if command in ("cancelar", "cancela", "cancelar edicion", "cancelar edición"):
                self.pending_office_edit = None
                self.say("Edición cancelada; el archivo no se modificó.")
                return
            self.say("Hay una edición pendiente. Di confirmar para guardarla o cancelar para descartarla.")
            return

        if self.pending_power_action:
            action = self.pending_power_action
            self.pending_power_action = None
            if command in ("confirmar", f"confirmar {action}", f"si {action}", f"sí {action}"):
                flag = "/s" if action == "apagar" else "/r"
                self.say(f"Confirmado. El equipo se {action} en un minuto. Di viernes cancelar apagado para cancelarlo.")
                subprocess.Popen(["shutdown", flag, "/t", "60"])
                return
            if command in ("cancelar", "cancela", "cancelar accion"):
                self.say("Acción cancelada.")
                return
            self.say("No recibí confirmación; no haré cambios de energía.")

        if command in ("hora", "dime la hora", "qué hora es", "que hora es"):
            self.say(f"Son las {datetime.now().strftime('%H:%M')}.")
        elif command in ("fecha", "dime la fecha", "qué fecha es", "que fecha es", "qué día es", "que dia es"):
            self.say(f"Hoy es {datetime.now().strftime('%d/%m/%Y')}.")
        elif command in ("ayuda", "qué puedes hacer", "que puedes hacer"):
            self.say("Puedo responder preguntas del equipo y usar mis funciones locales sin internet. También puedo abrir WhatsApp y Office, buscar y leer documentos de Word, Excel y PowerPoint, y añadir texto a esos archivos solo después de tu confirmación. No accedo directamente a tus chats ni envío mensajes; puedo buscar exportaciones .txt que selecciones manualmente. Las búsquedas generales requieren conexión. También digo la hora y fecha, guardo notas y recordatorios, controlo volumen y música, o apago y reinicio con confirmación. Di viernes salir o viernes cierra el asistente para terminar.")
        elif command.startswith(("busca documento ", "busca archivo ", "busca archivos de office ")):
            query = office_document_query(command, "search")
            if not query:
                self.say("Di busca documento seguido del nombre del archivo.")
            else:
                matches, errors = find_office_documents(query)
                if matches:
                    names = "; ".join(f"{path.name} en {path.parent.name}" for path in matches)
                    self.say(f"Encontré {len(matches)} archivo(s): {names}.")
                elif errors:
                    self.say("No encontré coincidencias en las ubicaciones que pude revisar; algunas carpetas no fueron accesibles.")
                else:
                    self.say("No encontré documentos de Office con ese nombre.")
        elif command.startswith(("lee documento ", "lee archivo ")):
            query = office_document_query(command, "read")
            matches, errors = find_office_documents(query, limit=2)
            if len(matches) > 1:
                names = "; ".join(f"{path.name} en {path.parent.name}" for path in matches)
                self.say(f"Hay más de una coincidencia: {names}. Especifica mejor el nombre.")
            elif not matches:
                message = "No encontré ese documento."
                if errors:
                    message += " Algunas carpetas no fueron accesibles."
                self.say(message)
            else:
                try:
                    content = read_office_document(matches[0])
                except (OSError, RuntimeError, ValueError) as error:
                    self.say(f"No pude leer el documento: {error}")
                else:
                    self.say(f"El documento dice: {content}" if content else "No encontré texto legible en el documento.")
        elif command.startswith(("agrega al documento ", "añade al documento ", "anade al documento ")):
            remainder = office_document_query(command, "append")
            query, separator, text = remainder.partition(" con el texto ")
            if not separator or not query.strip() or not text.strip():
                self.say("Di: agrega al documento [nombre] con el texto [contenido].")
            else:
                matches, errors = find_office_documents(query.strip(), limit=2)
                if len(matches) != 1:
                    if matches:
                        names = "; ".join(f"{path.name} en {path.parent.name}" for path in matches)
                        self.say(f"Hay varias coincidencias: {names}. Especifica mejor el nombre.")
                    else:
                        self.say("No encontré ese documento." + (" Algunas carpetas no fueron accesibles." if errors else ""))
                elif not is_editable_office_document(matches[0]):
                    self.say("Solo puedo añadir texto a archivos de Word, Excel, PowerPoint o CSV.")
                else:
                    self.pending_office_edit = (matches[0], text.strip())
                    self.say(f"¿Confirmas añadir ese texto a {matches[0].name}? Di confirmar o cancelar.")
        elif command in WHATSAPP_HISTORY_IMPORT_COMMANDS:
            self.select_whatsapp_export_folder()
        elif command.startswith(WHATSAPP_HISTORY_SEARCH_PREFIXES):
            prefix = next(
                prefix for prefix in WHATSAPP_HISTORY_SEARCH_PREFIXES
                if command.startswith(prefix)
            )
            query = command[len(prefix):].strip()
            if query:
                self.search_whatsapp_history(query)
            else:
                self.say("Di busca en WhatsApp seguido de una palabra o frase.")
        elif parse_whatsapp_message(command):
            phone, message = parse_whatsapp_message(command)
            try:
                url = whatsapp_chat_url(phone, message)
            except ValueError as error:
                self.say(str(error))
            else:
                import webbrowser

                if webbrowser.open(url):
                    self.say("Abrí WhatsApp con el mensaje preparado. Revísalo y envíalo tú; no he enviado nada.")
                else:
                    self.say("No pude abrir el enlace de WhatsApp.")
        elif command.startswith(("busca ", "buscar ", "búscame ", "buscame ")):
            query = re.sub(r"^(busca|buscar|búscame|buscame)\s+", "", command)
            if query:
                if is_whatsapp_question(command):
                    self.say("No puedo acceder directamente a tus chats. Para buscar una exportación local, di importa historial de WhatsApp y luego busca en WhatsApp [palabra o frase].")
                elif is_office_request(command):
                    self.say("Para buscar un documento di: busca documento [nombre]. Para leerlo di: lee documento [nombre].")
                elif is_local_question(command):
                    self.say(answer_local_question(command))
                else:
                    self.say(answer_web_question(query))
        elif command.startswith(("abre ", "abrir ")):
            self.open_app(re.sub(r"^(abre|abrir)\s+", "", command))
        elif command.startswith(("anota ", "nota ")):
            note = re.sub(r"^(anota|nota)\s+", "", command)
            if note:
                destination = data_directory() / "notas.txt"
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("a", encoding="utf-8") as file:
                    file.write(f"{datetime.now():%Y-%m-%d %H:%M} - {note}\n")
                self.say("Nota guardada en este equipo.")
        elif command in ("lee notas", "leer notas", "mis notas"):
            self.read_notes()
        elif command.startswith(("recuérdame ", "recuerdame ")):
            self.add_reminder(command)
        elif command in ("lee recordatorios", "leer recordatorios", "mis recordatorios"):
            self.read_reminders()
        elif command in ("sube volumen", "aumenta volumen", "baja volumen", "disminuye volumen", "silencia", "quita silencio"):
            self.media_key({"sube volumen": 0xAF, "aumenta volumen": 0xAF,
                            "baja volumen": 0xAE, "disminuye volumen": 0xAE,
                            "silencia": 0xAD, "quita silencio": 0xAD}[command])
            self.say("Listo.")
        elif command in ("pausa música", "pausa musica", "reanuda música", "reanuda musica", "siguiente canción", "siguiente cancion"):
            self.media_key({"siguiente canción": 0xB0, "siguiente cancion": 0xB0}.get(command, 0xB3))
            self.say("Listo.")
        elif command in ("apaga el equipo", "apagar el equipo", "apaga la computadora", "apagar la computadora"):
            self.pending_power_action = "apagar"
            self.say("¿Confirmas apagar el equipo? Di viernes confirmar apagar o viernes cancelar.")
        elif command in ("reinicia el equipo", "reiniciar el equipo", "reinicia la computadora", "reiniciar la computadora"):
            self.pending_power_action = "reiniciar"
            self.say("¿Confirmas reiniciar el equipo? Di viernes confirmar reiniciar o viernes cancelar.")
        elif command in ("cancela apagado", "cancelar apagado", "cancela reinicio", "cancelar reinicio"):
            subprocess.Popen(["shutdown", "/a"])
            self.say("Se canceló el apagado pendiente, si lo había.")
        elif is_local_question(command):
            self.say(answer_local_question(command))
        elif is_whatsapp_question(command):
            self.say("No puedo acceder directamente a tus chats. Para buscar una exportación local, di importa historial de WhatsApp y luego busca en WhatsApp [palabra o frase].")
        elif is_office_request(command):
            self.say("Para buscar un documento di: busca documento [nombre]. Para leerlo di: lee documento [nombre].")
        else:
            self.say(answer_web_question(command))

    def select_whatsapp_export_folder(self):
        try:
            import tkinter as tk
            from tkinter import filedialog
        except ImportError as error:
            self.say(f"No está disponible el selector de carpetas: {error}")
            return

        try:
            root = tk.Tk()
            try:
                root.withdraw()
                root.attributes("-topmost", True)
                directory = filedialog.askdirectory(
                    title="Selecciona la carpeta de exportaciones de WhatsApp",
                    mustexist=True,
                )
            finally:
                root.destroy()
        except tk.TclError as error:
            self.say(f"No pude abrir el selector de carpetas: {error}")
            return

        if not directory:
            self.say("Selección cancelada; no cambié la carpeta guardada.")
            return
        try:
            save_export_directory(
                directory, data_directory() / "whatsapp_export_directory.txt"
            )
        except (OSError, ValueError) as error:
            self.say(f"No pude guardar esa carpeta: {error}")
            return
        self.say("Carpeta guardada. Aún no he leído los chats; di busca en WhatsApp seguido de una palabra o frase.")

    def search_whatsapp_history(self, query):
        try:
            directory = load_export_directory(
                data_directory() / "whatsapp_export_directory.txt"
            )
            if directory is None:
                self.say("Primero di importa historial de WhatsApp y selecciona la carpeta con tus exportaciones .txt.")
                return
            matches, total, scanned, skipped = search_exported_messages(
                directory, query
            )
        except (OSError, ValueError) as error:
            self.say(f"No pude buscar en las exportaciones de WhatsApp: {error}")
            return

        if not total:
            if skipped:
                self.say(f"No encontré coincidencias. No pude leer {skipped} archivo(s); revisa sus permisos.")
            elif not scanned:
                self.say("No encontré archivos .txt en la carpeta seleccionada. Exporta un chat de WhatsApp y vuelve a seleccionar la carpeta.")
            else:
                self.say(f"No encontré “{query}” en las {scanned} exportación(es) revisadas.")
            return

        details = "; ".join(
            f"{chat}, línea {line_number}: {text}"
            for chat, line_number, text in matches
        )
        message = f"Encontré {total} coincidencia(s) en {scanned} exportación(es): {details}."
        if total > len(matches):
            message += f" Muestro {len(matches)}."
        if skipped:
            message += f" No pude leer {skipped} archivo(s)."
        self.say(message)

    def open_app(self, name):
        import webbrowser

        apps = {
            "bloc de notas": ["notepad.exe"],
            "notepad": ["notepad.exe"],
            "calculadora": ["calc.exe"],
            "explorador": ["explorer.exe"],
            "explorador de archivos": ["explorer.exe"],
            "navegador": None,
            "youtube": None,
        }
        if office_app_name(name):
            try:
                application = open_office_app(name)
            except (FileNotFoundError, OSError) as error:
                self.say(f"No pude abrir {name}: {error}")
                return
            self.say(f"Abriendo {application}.")
            return
        elif name in ("whatsapp", "whats app"):
            try:
                open_whatsapp()
            except OSError as error:
                self.say(f"No pude abrir WhatsApp: {error}")
                return
            self.say("Abriendo WhatsApp.")
            return
        elif name == "navegador":
            webbrowser.open("about:blank")
        elif name == "internet":
            webbrowser.open("https://www.google.com")
        elif name == "youtube":
            webbrowser.open("https://www.youtube.com")
        elif name in apps and apps[name]:
            subprocess.Popen(apps[name])
        else:
            self.say("No encontré esa aplicación. Puedes pedirme abrir bloc de notas, calculadora, explorador, navegador, WhatsApp o Word, Excel, PowerPoint, Outlook, OneNote o Access.")
            return
        self.say(f"Abriendo {name}.")

    def add_reminder(self, command):
        match = re.search(r"\ben\s+(\d+)\s+(minutos?|horas?)\b", command)
        if not match:
            self.say("Para crear un recordatorio, di por ejemplo: viernes recuérdame llamar a Ana en 10 minutos.")
            return
        amount = int(match.group(1))
        if amount < 1:
            self.say("El tiempo debe ser de al menos un minuto.")
            return
        unit = match.group(2)
        delta = timedelta(hours=amount) if unit.startswith("hora") else timedelta(minutes=amount)
        message = command[:match.start()].replace("recuérdame", "").replace("recuerdame", "").strip()
        if not message:
            self.say("Dime qué debo recordarte.")
            return
        due = datetime.now() + delta
        self.reminders.append({"text": message, "due": due.isoformat(timespec="seconds")})
        self.save_reminders()
        self.say(f"Te recordaré {message} en {amount} {unit}.")

    def read_notes(self):
        path = data_directory() / "notas.txt"
        try:
            notes = path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            self.say("Todavía no tienes notas.")
            return
        recent_notes = notes[-3:]
        if not recent_notes:
            self.say("Todavía no tienes notas.")
            return
        self.say("Tus notas más recientes son: " + ". ".join(recent_notes))

    def read_reminders(self):
        if not self.reminders:
            self.say("No tienes recordatorios pendientes.")
            return
        descriptions = []
        for reminder in self.reminders[:5]:
            due = datetime.fromisoformat(reminder["due"]).strftime("%H:%M")
            descriptions.append(f"{reminder['text']} a las {due}")
        self.say("Tus próximos recordatorios son: " + ". ".join(descriptions))

    @staticmethod
    def media_key(key):
        user32 = ctypes.windll.user32
        user32.keybd_event(key, 0, 0, 0)
        user32.keybd_event(key, 0, 2, 0)

    def run(self):
        self.say("Hola, soy VIERNES. Ya estoy lista. Di viernes antes de una orden.")
        block_frames = int(SAMPLE_RATE * LIVE_AUDIO_CHUNK_SECONDS)
        audio_queue = Queue(maxsize=MICROPHONE_QUEUE_CHUNKS)
        overflow_warning = Event()

        def audio_callback(audio, frames, time_info, status):
            if status:
                print(f"Advertencia del micrófono: {status}")
            if self.speaking.is_set():
                return
            try:
                audio_queue.put_nowait(audio.copy().reshape(-1))
            except Full:
                if not overflow_warning.is_set():
                    print("Advertencia: cola del micrófono llena; se descartó audio.")
                    overflow_warning.set()

        try:
            with self.sounddevice.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=block_frames,
                callback=audio_callback,
            ) as stream:
                chunks = microphone_chunks(audio_queue, self.check_reminders, overflow_warning)
                utterances = speech_utterances(chunks)
                try:
                    for utterance in utterances:
                        self.process_audio(self.numpy.concatenate(utterance))
                        if not self.running:
                            break
                finally:
                    utterances.close()
                    chunks.close()
        except KeyboardInterrupt:
            self.say("Hasta luego.")
        except self.sounddevice.PortAudioError as error:
            raise SystemExit(f"Error al usar el micrófono: {error}") from error


def setup():
    require_dependencies()
    download_vosk_model()
    print("Configuración local completada. Ya puedes ejecutar: python jarvis.py")


def main():
    parser = argparse.ArgumentParser(description="Asistente de voz local VIERNES para Windows.")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--setup", action="store_true", help="Descarga los modelos locales de voz.")
    options.add_argument("--delete-profile", action="store_true", help="Elimina el perfil de voz local.")
    options.add_argument("--install-startup", action="store_true", help="Inicia VIERNES al entrar en Windows.")
    options.add_argument("--uninstall-startup", action="store_true", help="Quita VIERNES del inicio automático.")
    args = parser.parse_args()

    if args.setup:
        setup()
    elif args.delete_profile:
        profile_path().unlink(missing_ok=True)
        if sys.platform == "win32":
            uninstall_startup()
        print("Perfil de voz eliminado; se desactivó el inicio automático.")
    elif args.install_startup:
        install_startup()
    elif args.uninstall_startup:
        uninstall_startup()
    else:
        try:
            Viernes().run()
        except (Exception, SystemExit) as error:
            log_path = data_directory() / "assistant.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as log:
                log.write(f"{datetime.now().isoformat(timespec='seconds')} - {error!r}\n")
            if Path(sys.executable).stem.lower() == "pythonw":
                ctypes.windll.user32.MessageBoxW(
                    0,
                    f"VIERNES encontró un error. Consulta este registro:\n{log_path}\n\n{error}",
                    APP_NAME,
                    0x10,
                )
            raise


if __name__ == "__main__":
    main()
