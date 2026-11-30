import base64
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from jarvis import Viernes, extract_wake_command, is_exit_command, load_speaker_model, speech_utterances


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

    def test_load_speaker_model_uses_current_dependency_tuple(self):
        from speechbrain.utils.fetching import LocalStrategy

        with TemporaryDirectory() as directory:
            encoder = Mock()
            dependencies = (None, None, None, encoder, None, None)
            with patch("jarvis.require_dependencies", return_value=dependencies), patch(
                "jarvis.data_directory", return_value=Path(directory)
            ):
                load_speaker_model()

            encoder.from_hparams.assert_called_once()
            self.assertEqual(
                encoder.from_hparams.call_args.kwargs["local_strategy"],
                LocalStrategy.COPY,
            )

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
