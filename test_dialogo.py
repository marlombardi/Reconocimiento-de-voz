import unittest
from unittest.mock import patch

import agenda
import dialogo as d


class DialogueTests(unittest.TestCase):
    def setUp(self):
        d.pendiente = None
        self.contacts = [{"id": "ana", "alias": "ana", "email": "ana@example.invalid"}]
        self.patches = [patch.object(agenda, "configured", return_value=True),
                        patch.object(agenda, "store", return_value={"contacts": self.contacts}),
                        patch.object(agenda, "create_event")]
        for p in self.patches: p.start()
        self.create = agenda.create_event

    def tearDown(self):
        d.pendiente = None
        for p in reversed(self.patches): p.stop()

    def say(self, text, rid="b"*32): return d.interpretar_dialogo(text, rid)

    def test_meet_now_followup(self):
        self.assertEqual(self.say("Crear un Meet con Ana"), "MESSAGE|0|AHORA O CUANDO")
        self.create.assert_not_called()
        self.assertEqual(self.say("Ahora", "c"*32), "MESSAGE|0|MEET CREADO")
        self.assertTrue(self.create.call_args.args[0]["immediate"])
        self.assertEqual(self.create.call_args.args[0]["id"], "b"*32)
        self.assertIsNone(d.pendiente)
        self.assertIsNone(self.say("Ahora"))
        self.create.assert_called_once()

    def test_contact_day_then_hour(self):
        self.assertEqual(self.say("Crear un Meet"), "MESSAGE|0|CON QUIEN")
        self.assertEqual(self.say("Con Ana"), "MESSAGE|0|AHORA O CUANDO")
        self.assertEqual(self.say("Mañana"), "MESSAGE|0|A QUE HORA")
        self.create.assert_not_called()
        self.assertEqual(self.say("Dieciocho"), "MESSAGE|0|MEET CREADO")
        self.assertIn("T18:00:00", self.create.call_args.args[0]["start"])
        self.assertEqual(self.create.call_args.args[0]["contact_ids"], ["ana"])

    def test_reminder_keeps_title(self):
        self.assertEqual(self.say("Recordame repasar Anatomía"), "MESSAGE|0|QUE DIA")
        self.assertEqual(self.say("Mañana a las 18"), "MESSAGE|0|RECORDATORIO CREADO")
        self.assertEqual(self.create.call_args.args[0]["title"], "repasar Anatomía")

    def test_replace_ambiguous_hour(self):
        self.assertEqual(self.say("Crear un Meet con Ana mañana a las seis"), "MESSAGE|0|HORA DE 24 H")
        self.assertEqual(self.say("18:30"), "MESSAGE|0|MEET CREADO")
        self.assertIn("T18:30:00", self.create.call_args.args[0]["start"])

    def test_cancel(self):
        self.say("Crear un Meet con Ana")
        self.assertEqual(self.say("Cancelar"), "MESSAGE|0|PEDIDO CANCELADO")
        self.assertIsNone(self.say("Ahora"))
        self.create.assert_not_called()

    def test_timer_interrupts_pending(self):
        for phrase in ["Pausar", "Estudiar Anatomía una hora", "Cuánto estudié hoy"]:
            self.say("Crear un Meet con Ana")
            self.assertIsNone(self.say(phrase))
            self.assertIsNone(d.pendiente)
        self.create.assert_not_called()

    def test_new_calendar_command_replaces_old(self):
        self.say("Crear un Meet con Ana")
        self.assertEqual(self.say("Recordame repasar Fisiología mañana a las 18", "d"*32), "MESSAGE|0|RECORDATORIO CREADO")
        self.assertEqual(self.create.call_args.args[0]["id"], "d"*32)
        self.assertEqual(self.create.call_args.args[0]["kind"], "reminder")

    def test_expires_and_unrelated_reply_does_not_execute(self):
        self.say("Crear un Meet con Ana")
        self.assertEqual(self.say("Hola"), "MESSAGE|0|REPETI LA RESPUESTA")
        with patch.object(d.time, "monotonic", return_value=d.pendiente["created"] + 181):
            self.assertEqual(self.say("Ahora"), "MESSAGE|0|REPETI PEDIDO ENTERO")
        self.create.assert_not_called()

    def test_failure_clears_pending(self):
        self.say("Crear un Meet con Ana")
        self.create.side_effect = ValueError("Resultado incierto")
        with self.assertRaises(ValueError): self.say("Ahora")
        self.assertIsNone(d.pendiente)

    def test_expiration_does_not_swallow_timer_control(self):
        self.say("Crear un Meet con Ana")
        with patch.object(d.time, "monotonic", return_value=d.pendiente["created"] + 181):
            self.assertIsNone(self.say("Pausar"))
        self.create.assert_not_called()

    def test_reported_mariano_requires_confirmation(self):
        self.contacts[:] = [{"id": "marian", "alias": "marian", "email": "marian@example.invalid"}]
        with patch.object(d, "store", return_value={"contacts": self.contacts}):
            self.assertEqual(self.say("Crear un Meet con Mariano"), "MESSAGE|0|QUISISTE MARIAN")
            self.create.assert_not_called()
            self.assertEqual(self.say("Sí"), "MESSAGE|0|AHORA O CUANDO")
            self.create.assert_not_called()
            self.assertEqual(self.say("Ahora"), "MESSAGE|0|MEET CREADO")
            self.assertEqual(self.create.call_args.args[0]["contact_ids"], ["marian"])

    def test_natural_confirmation_and_negative_replies(self):
        for phrase in ["Sí.", "Sí, sí.", "Sí, correcto.", "Sí, Marian", "Sí, ese", "Claro que sí", "Confirmo", "Sí por favor"]:
            self.assertTrue(d.confirmar_contacto(phrase, "marian"), phrase)
        for phrase in ["No", "Sí, pero otro", "Sí, Bati", "Crear un Meet", "Hola", "Marian", "No es Marian", "Sí, cancelar"]:
            self.assertFalse(d.confirmar_contacto(phrase, "marian"), phrase)

    def test_group_followups_and_name_confirmation(self):
        self.contacts[:] = [{"id":"marian","alias":"marian","email":"m@example.invalid"},{"id":"bati","alias":"bati","email":"b@example.invalid"}]
        with patch.object(d,"store",return_value={"contacts":self.contacts}):
            self.assertEqual(self.say("Crear un Meet con Mariano y Bati"),"MESSAGE|0|QUISISTE MARIAN")
            self.create.assert_not_called()
            self.assertEqual(self.say("Sí, correcto"),"MESSAGE|0|AHORA O CUANDO")
            self.assertEqual(self.say("Ahora"),"MESSAGE|0|MEET CREADO")
            self.assertEqual(self.create.call_args.args[0]["contact_ids"],["marian","bati"])

    def test_repeat_both_names_replaces_incomplete_group(self):
        self.contacts.append({"id":"luli","alias":"luli","email":"l@example.invalid"})
        with patch.object(d,"store",return_value={"contacts":self.contacts}):
            self.assertEqual(self.say("Crear Meet ahora con Ana y desconocida"),"MESSAGE|0|REPETI LOS NOMBRES")
            self.create.assert_not_called()
            self.assertEqual(self.say("Ana y Luli"),"MESSAGE|0|MEET CREADO")
            self.assertEqual(len(self.create.call_args.args[0]["contact_ids"]),2)


if __name__ == "__main__": unittest.main()
