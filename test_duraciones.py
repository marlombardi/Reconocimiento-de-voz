import itertools
import unittest

from comandos import interpretar


class DurationCommands(unittest.TestCase):
    def test_hours_and_minutes(self):
        for duration, minutes in [
            ("una hora", 60), ("1 hora", 60), ("1 h", 60),
            ("media hora", 30), ("un cuarto de hora", 15),
            ("tres cuartos de hora", 45), ("una hora y media", 90),
            ("una hora y cuarto", 75), ("dos horas", 120),
            ("una hora y veinte", 80),
            ("dos horas y treinta minutos", 150), ("1h30", 90),
            ("1h 30min", 90), ("1,5 horas", 90), ("1.5 horas", 90),
            ("noventa minutos", 90), ("ciento veinte minutos", 120),
            ("ciento ochenta minutos", 180), ("veintiún minutos", 21),
            ("cuarenta y cinco minutos", 45), ("dieciocho minutos", 18),
            ("45", 45),
        ]:
            with self.subTest(duration=duration):
                self.assertEqual(interpretar(f"Voy a estudiar Anatomía {duration}"),
                                 f"START|{minutes}|ANATOMIA")

    def test_order_is_independent(self):
        for parts in itertools.permutations(["estudiar", "anatomía", "una hora"]):
            phrase = " ".join(parts)
            self.assertEqual(interpretar(phrase), "START|60|ANATOMIA", phrase)
        for phrase in [
            "Durante una hora quiero estudiar Anatomía",
            "Quiero estudiar por una hora Anatomía, por favor",
            "Una hora de estudio de Anatomía",
            "Anatomía, poneme una hora",
            "Iniciar una sesión de estudio de Anatomía durante una hora",
            "Voy a estudiar   ANATOMÍA durante 1 HORA.",
        ]:
            self.assertEqual(interpretar(phrase), "START|60|ANATOMIA", phrase)

    def test_other_subjects_and_free_study(self):
        for subject in ["Fisiología", "Cirugía", "Salud Pública", "Medicina Interna", "Medicina del Trabajo"]:
            expected = subject.upper().replace("Í", "I").replace("Ú", "U")[:18]
            for phrase in [f"Estudiar {subject} una hora", f"Una hora de {subject} quiero estudiar"]:
                self.assertEqual(interpretar(phrase), f"START|60|{expected}", phrase)
            self.assertEqual(interpretar(f"Iniciar estudio de {subject}"), f"FREE|0|{expected}")

    def test_invalid_duration_never_becomes_free_study(self):
        for duration in ["cero minutos", "0 horas", "cuatro horas", "181 minutos",
                         "-5 minutos", "-1 hora", "1h75", "1.01 horas",
                         "una hora o dos horas", "45 minutos o 60 minutos",
                         "una hora y setenta", "-1h30", "muchas horas"]:
            with self.subTest(duration=duration):
                self.assertEqual(interpretar(f"Estudiar Anatomía {duration}"), "UNKNOWN|0|")
        for phrase in ["Estudio libre de Anatomía una hora", "Descansar dos horas"]:
            self.assertEqual(interpretar(phrase), "UNKNOWN|0|")

    def test_break_hours(self):
        self.assertEqual(interpretar("Descansar media hora"), "BREAK|30|")
        self.assertEqual(interpretar("Diez minutos de descanso"), "BREAK|10|")


if __name__ == "__main__":
    unittest.main()
