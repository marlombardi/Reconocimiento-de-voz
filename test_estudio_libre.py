import unittest
from comandos import interpretar

class FreeStudyCommands(unittest.TestCase):
    def test_free_start(self):
        for phrase, subject in [
            ("Iniciar estudio de Anatomía", "ANATOMIA"),
            ("Empezar estudio libre de Fisiología", "FISIOLOGIA"),
            ("Estudiar Farmacología", "FARMACOLOGIA"),
            ("Iniciar cronómetro de Bioquímica", "BIOQUIMICA"),
            ("Estudiar Anatomía sin temporizador", "ANATOMIA"),
            ("Iniciar estudio de Cirugía", "CIRUGIA"),
            ("Estudiar Salud Pública", "SALUD PUBLICA"),
            ("Iniciar estudio libre", "ESTUDIO"),
        ]:
            self.assertEqual(interpretar(phrase), f"FREE|0|{subject}", phrase)
    def test_existing_pomodoro_stays_timed(self):
        for phrase, result in [
            ("Estudiar Anatomía 45 minutos", "START|45|ANATOMIA"),
            ("Estudiar Anatomía cuarenta y cinco minutos", "START|45|ANATOMIA"),
            ("Empezar un Pomodoro", "START|25|ESTUDIO"),
            ("Iniciar Pomodoro de Anatomía", "START|25|ANATOMIA"),
            ("Descansar diez minutos", "BREAK|10|"),
        ]:
            self.assertEqual(interpretar(phrase), result, phrase)
    def test_lifecycle_and_time(self):
        for phrase, result in [
            ("Pausar estudio", "PAUSE|0|"),
            ("Reanudar estudio", "RESUME|0|"),
            ("Finalizar estudio", "STOP|0|"),
            ("Terminar sesión", "STOP|0|"),
            ("Reiniciar contador", "RESET|0|"),
            ("Cuánto tiempo llevo", "STATUS|0|"),
        ]:
            self.assertEqual(interpretar(phrase), result, phrase)

if __name__ == "__main__": unittest.main()
