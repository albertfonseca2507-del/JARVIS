import unittest
from unittest.mock import Mock

from jarvis import Viernes, extract_wake_command, is_exit_command, speech_utterances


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
