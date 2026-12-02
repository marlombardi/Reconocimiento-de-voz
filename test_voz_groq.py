import io
import os
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import requests
import voz_groq as g


class GroqTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"GROQ_API_KEY": "test-only-private"})
        self.env.start()
        self.audio = np.array([-0.5, 0, 0.5] * 8000, dtype=np.float32)

    def tearDown(self):
        self.env.stop()

    def test_wav_and_spanish_transcription(self):
        with patch.object(g.requests, "post", return_value=SimpleNamespace(status_code=200, json=lambda: {"text": " Estudiar Anatomía una hora "})) as post:
            self.assertEqual(g.transcribir(self.audio), "Estudiar Anatomía una hora")
            args = post.call_args.kwargs
            self.assertEqual(post.call_args.args[0], "https://api.groq.com/openai/v1/audio/transcriptions")
            self.assertEqual(args["data"]["model"], "whisper-large-v3-turbo")
            self.assertEqual(args["data"]["language"], "es")
            with wave.open(io.BytesIO(args["files"]["file"][1])) as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 16000))
                self.assertEqual(wav.getnframes(), len(self.audio))
                self.assertTrue(np.array_equal(np.frombuffer(wav.readframes(len(self.audio)), dtype="<i2"), self.audio * 32768))
            post.assert_called_once()

    def test_failures_do_not_retry_or_expose_provider_body(self):
        for status in [401, 429, 503]:
            with patch.object(g.requests, "post", return_value=SimpleNamespace(status_code=status, text="private content")) as post:
                with self.assertRaises(g.VozNoDisponible) as caught:
                    g.transcribir(self.audio)
                self.assertNotIn("private", str(caught.exception))
                post.assert_called_once()
        with patch.object(g.requests, "post", side_effect=requests.Timeout) as post:
            with self.assertRaises(g.VozNoDisponible): g.transcribir(self.audio)
            post.assert_called_once()

    def test_invalid_payload(self):
        for payload in [None, {}, {"text": 42}, {"text": "a" * 2001}]:
            with patch.object(g.requests, "post", return_value=SimpleNamespace(status_code=200, json=lambda: payload)):
                with self.assertRaises(g.VozNoDisponible): g.transcribir(self.audio)

    def test_missing_key_never_posts(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}), patch.object(g.requests, "post") as post:
            with self.assertRaises(g.VozNoDisponible): g.transcribir(self.audio)
            post.assert_not_called()


if __name__ == "__main__": unittest.main()
