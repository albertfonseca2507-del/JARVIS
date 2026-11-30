import base64
import tempfile
import unittest
import urllib.error
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from jarvis import (
    SAMPLE_RATE,
    Viernes,
    download_vosk_model,
    extract_wake_command,
    is_exit_command,
    speech_utterances,
)


class VoiceCommandTests(unittest.TestCase):
    def test_extracts_wake_word_and_command(self):
        self.assertEqual(extract_wake_command("Oye, viernes, abre la calculadora."), "abre la calculadora")

    def test_requires_wake_word_at_start_as_a_separate_word(self):
        self.assertIsNone(extract_wake_command("mañana viernes abre la calculadora"))
        self.assertIsNone(extract_wake_command("vierneses abre la calculadora"))

    def test_accepts_voice_exit_phrases(self):
        self.assertTrue(is_exit_command("cierra el asistente"))
        self.assertTrue(is_exit_command("cancela el programa jarvis"))
        self.assertFalse(is_exit_command("cancela el apagado"))

    def test_exit_command_stops_assistant_and_clears_pending_action(self):
        assistant = Viernes.__new__(Viernes)
        assistant.running = True
        assistant.pending_power_action = "apagar"
        assistant.wake_until = 10
        assistant.say = Mock()

        assistant.execute("cancela el programa jarvis")

        self.assertFalse(assistant.running)
        self.assertIsNone(assistant.pending_power_action)
        self.assertEqual(assistant.wake_until, 0)
        assistant.say.assert_called_once_with("Cerrando VIERNES. Hasta luego.")

    def test_say_uses_windows_speech_and_passes_text_as_input(self):
        assistant = Viernes.__new__(Viernes)
        assistant.speaking = Event()
        text = "Prueba; el texto no se interpreta como código."

        with patch("jarvis.subprocess.run") as run:
            assistant.say(text)

        command = run.call_args.args[0]
        self.assertEqual(command[:3], ["powershell.exe", "-NoProfile", "-NonInteractive"])
        self.assertIn("System.Speech", command[4])
        expected = base64.b64encode(text.encode("utf-8")).decode("ascii")
        self.assertEqual(run.call_args.kwargs["input"], expected)
        self.assertTrue(run.call_args.kwargs["check"])
        self.assertFalse(assistant.speaking.is_set())

    def test_wake_command_does_not_require_speaker_verification(self):
        assistant = Viernes.__new__(Viernes)
        assistant.numpy = Mock()
        assistant.wake_until = 0.0
        assistant.transcribe = Mock(return_value="viernes hora")
        assistant.execute = Mock()
        assistant.verify_speaker = Mock(return_value=False)
        segment = Mock(size=SAMPLE_RATE)

        with patch("jarvis.speech_segment", return_value=segment):
            assistant.process_audio(Mock())

        assistant.verify_speaker.assert_not_called()
        assistant.execute.assert_called_once_with("hora")

    def test_local_questions_use_local_answers(self):
        assistant = Viernes.__new__(Viernes)
        assistant.pending_power_action = None
        assistant.say = Mock()

        with patch("jarvis.is_local_question", return_value=True), patch(
            "jarvis.answer_local_question", return_value="Datos locales."
        ) as local_answer, patch("jarvis.answer_web_question") as web_answer:
            assistant.execute("qué navegadores tengo")

        local_answer.assert_called_once_with("qué navegadores tengo")
        web_answer.assert_not_called()
        assistant.say.assert_called_once_with("Datos locales.")

    def test_unknown_questions_use_web_answers(self):
        assistant = Viernes.__new__(Viernes)
        assistant.pending_power_action = None
        assistant.say = Mock()

        with patch("jarvis.is_local_question", return_value=False), patch(
            "jarvis.answer_web_question", return_value="Respuesta web."
        ) as web_answer:
            assistant.execute("quién descubrió Neptuno")

        web_answer.assert_called_once_with("quién descubrió Neptuno")
        assistant.say.assert_called_once_with("Respuesta web.")

    def test_whatsapp_history_questions_stay_local(self):
        assistant = Viernes.__new__(Viernes)
        assistant.pending_power_action = None
        assistant.say = Mock()

        with patch("jarvis.is_local_question", return_value=False), patch(
            "jarvis.answer_web_question"
        ) as web_answer:
            assistant.execute("quién me mandó un mensaje")

        web_answer.assert_not_called()
        assistant.say.assert_called_once()
        self.assertIn("exportación local", assistant.say.call_args.args[0])

    def test_import_history_command_opens_folder_picker(self):
        assistant = Viernes.__new__(Viernes)
        assistant.pending_power_action = None
        assistant.say = Mock()

        with patch.object(assistant, "select_whatsapp_export_folder") as select_folder:
            assistant.execute("importa historial de whatsapp")

        select_folder.assert_called_once_with()

    def test_folder_picker_saves_only_the_user_selected_path(self):
        assistant = Viernes.__new__(Viernes)
        assistant.say = Mock()

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export_folder = root / "export"
            export_folder.mkdir()
            (export_folder / "Chat.txt").write_text(
                "mensaje privado", encoding="utf-8"
            )
            settings_directory = root / "settings"
            dialog = Mock()
            with patch("tkinter.Tk", return_value=dialog), patch(
                "tkinter.filedialog.askdirectory",
                return_value=str(export_folder),
            ) as choose_folder, patch(
                "jarvis.data_directory", return_value=settings_directory
            ):
                assistant.select_whatsapp_export_folder()

            settings = settings_directory / "whatsapp_export_directory.txt"
            self.assertEqual(
                settings.read_text(encoding="utf-8"), str(export_folder.resolve())
            )
            self.assertNotIn(
                "mensaje privado", settings.read_text(encoding="utf-8")
            )
            choose_folder.assert_called_once_with(
                title="Selecciona la carpeta de exportaciones de WhatsApp",
                mustexist=True,
            )
            dialog.destroy.assert_called_once_with()

    def test_cancelling_folder_picker_does_not_change_saved_folder(self):
        assistant = Viernes.__new__(Viernes)
        assistant.say = Mock()

        with tempfile.TemporaryDirectory() as directory:
            settings_directory = Path(directory) / "settings"
            dialog = Mock()
            with patch("tkinter.Tk", return_value=dialog), patch(
                "tkinter.filedialog.askdirectory", return_value=""
            ), patch("jarvis.data_directory", return_value=settings_directory):
                assistant.select_whatsapp_export_folder()

            self.assertFalse(settings_directory.exists())
            self.assertIn("Selección cancelada", assistant.say.call_args.args[0])

    def test_whatsapp_export_search_stays_local(self):
        assistant = Viernes.__new__(Viernes)
        assistant.pending_power_action = None
        assistant.say = Mock()
        match = ("Familia", 12, "Nos vemos el sábado")

        with patch("jarvis.load_export_directory", return_value=Path("exports")), patch(
            "jarvis.search_exported_messages",
            return_value=([match], 1, 1, 0),
        ) as search, patch("jarvis.answer_web_question") as web_answer:
            assistant.execute("busca en whatsapp sábado")

        search.assert_called_once_with(Path("exports"), "sábado")
        web_answer.assert_not_called()
        self.assertIn("Nos vemos el sábado", assistant.say.call_args.args[0])

    def test_whatsapp_export_search_prompts_for_folder_when_unconfigured(self):
        assistant = Viernes.__new__(Viernes)
        assistant.pending_power_action = None
        assistant.say = Mock()

        with tempfile.TemporaryDirectory() as directory, patch(
            "jarvis.data_directory", return_value=Path(directory)
        ), patch("jarvis.answer_web_question") as web_answer:
            assistant.execute("busca en whatsapp cita")

        web_answer.assert_not_called()
        self.assertIn("importa historial de WhatsApp", assistant.say.call_args.args[0])

    def test_searches_for_private_office_or_whatsapp_data_do_not_use_web(self):
        for command in ("busca mis documentos", "busca mensajes recientes de WhatsApp"):
            assistant = Viernes.__new__(Viernes)
            assistant.pending_power_action = None
            assistant.say = Mock()

            with self.subTest(command=command), patch(
                "jarvis.is_local_question", return_value=False
            ), patch("jarvis.answer_web_question") as web_answer:
                assistant.execute(command)

            web_answer.assert_not_called()

    def test_office_edit_requires_explicit_confirmation(self):
        assistant = Viernes.__new__(Viernes)
        assistant.pending_power_action = None
        assistant.pending_office_edit = None
        assistant.say = Mock()
        path = Path("presupuesto.csv")

        with patch("jarvis.find_office_documents", return_value=([path], 0)), patch(
            "jarvis.append_to_office_document"
        ) as append:
            assistant.execute("agrega al documento presupuesto con el texto total cien")
            append.assert_not_called()
            self.assertIsNotNone(assistant.pending_office_edit)

            assistant.execute("confirmar")

        append.assert_called_once_with(path, "total cien")
        self.assertIsNone(assistant.pending_office_edit)

    def test_office_edit_can_be_cancelled_without_writing(self):
        assistant = Viernes.__new__(Viernes)
        assistant.pending_power_action = None
        assistant.pending_office_edit = (Path("presupuesto.csv"), "texto")
        assistant.say = Mock()

        with patch("jarvis.append_to_office_document") as append:
            assistant.execute("cancelar")

        append.assert_not_called()
        self.assertIsNone(assistant.pending_office_edit)
        assistant.say.assert_called_once_with("Edición cancelada; el archivo no se modificó.")

    def test_whatsapp_message_is_opened_for_manual_review(self):
        assistant = Viernes.__new__(Viernes)
        assistant.pending_power_action = None
        assistant.say = Mock()

        with patch("jarvis.whatsapp_chat_url", return_value="https://wa.me/example") as make_url, patch(
            "webbrowser.open", return_value=True
        ) as open_browser:
            assistant.execute("prepara mensaje de whatsapp para +1 555 123 4567 mensaje hola")

        make_url.assert_called_once_with("+1 555 123 4567", "hola")
        open_browser.assert_called_once_with("https://wa.me/example")
        self.assertIn("no he enviado nada", assistant.say.call_args.args[0])

    def test_browser_opens_without_requiring_an_internet_homepage(self):
        assistant = Viernes.__new__(Viernes)
        assistant.say = Mock()

        with patch("webbrowser.open") as open_browser:
            assistant.open_app("navegador")

        open_browser.assert_called_once_with("about:blank")
        assistant.say.assert_called_once_with("Abriendo navegador.")

    def test_office_and_whatsapp_apps_use_their_local_launchers(self):
        assistant = Viernes.__new__(Viernes)
        assistant.say = Mock()

        with patch("jarvis.open_office_app", return_value="Microsoft Word") as open_office:
            assistant.open_app("word")

        open_office.assert_called_once_with("word")
        assistant.say.assert_called_with("Abriendo Microsoft Word.")

        assistant.say.reset_mock()
        with patch("jarvis.open_whatsapp") as open_whatsapp_app:
            assistant.open_app("whatsapp")

        open_whatsapp_app.assert_called_once_with()
        assistant.say.assert_called_once_with("Abriendo WhatsApp.")

    def test_existing_voice_model_is_used_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            models = Path(directory) / "models"
            target = models / "vosk-model-small-es-0.42"
            (target / "conf").mkdir(parents=True)

            with patch("jarvis.model_directory", return_value=models), patch(
                "jarvis.urllib.request.urlretrieve"
            ) as download:
                self.assertEqual(download_vosk_model(), target)

        download.assert_not_called()

    def test_first_voice_model_download_explains_internet_requirement(self):
        with tempfile.TemporaryDirectory() as directory:
            models = Path(directory) / "models"
            with patch("jarvis.model_directory", return_value=models), patch(
                "jarvis.urllib.request.urlretrieve",
                side_effect=urllib.error.URLError("offline"),
            ):
                with self.assertRaisesRegex(SystemExit, "primera instalación necesita internet"):
                    download_vosk_model()

    def test_speech_is_emitted_after_short_silence(self):
        quiet = [0.0] * 100
        voice = [0.1] * 100

        utterances = list(speech_utterances([quiet, voice, voice, quiet, quiet, quiet]))

        self.assertEqual(len(utterances), 1)
        self.assertEqual(len(utterances[0]), 6)

    def test_silence_does_not_create_an_utterance(self):
        quiet = [0.0] * 100

        self.assertEqual(list(speech_utterances([quiet] * 10)), [])


if __name__ == "__main__":
    unittest.main()
