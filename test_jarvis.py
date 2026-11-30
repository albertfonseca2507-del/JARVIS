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

    def test_browser_opens_without_requiring_an_internet_homepage(self):
        assistant = Viernes.__new__(Viernes)
        assistant.say = Mock()

        with patch("webbrowser.open") as open_browser:
            assistant.open_app("navegador")

        open_browser.assert_called_once_with("about:blank")
        assistant.say.assert_called_once_with("Abriendo navegador.")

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
