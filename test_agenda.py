import os
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import agenda as a

class AgendaTests(unittest.TestCase):
    def setUp(self):
        self.contacts = [{"id": "ana-id", "alias": "ana", "email": "ana@example.invalid", "name": "Ana"}]
        self.rows = {}
        self.calls = []
        self.patches = [patch.object(a, "store", self.store), patch.object(a, "credentials", return_value=SimpleNamespace(token="test-only")), patch.object(a, "configured", return_value=True)]
        for p in self.patches: p.start()
    def tearDown(self):
        for p in reversed(self.patches): p.stop()
    def store(self, op, **kw):
        if op == "contacts": return {"contacts": self.contacts}
        if op == "claim_action":
            created = kw["id"] not in self.rows
            if created:
                import json
                self.rows[kw["id"]] = {**kw, "status": "processing", "payload": json.dumps(kw["payload"])}
            return {"created": created, "action": self.rows[kw["id"]]}
        if op == "update_action":
            import json
            self.rows[kw["id"]].update(status=kw["status"], result=json.dumps(kw["result"]))
            return {"ok": True}
        raise AssertionError(op)
    def event(self):
        return {"id": "a"*32, "kind": "meet", "title": "Estudiar", "start": (datetime.now(a.TZ)+timedelta(days=2)).replace(microsecond=0).isoformat(), "duration": 45, "reminder_minutes": 10, "contact_ids": ["ana-id"]}
    def test_insert_and_retry_invites_once(self):
        p = self.event()
        with patch.object(a.requests, "post", return_value=SimpleNamespace(ok=True, json=lambda: {"htmlLink": "https://example.invalid/event", "hangoutLink": "https://example.invalid/meet"})) as send:
            first = a.create_event(p)
            self.assertEqual(a.create_event(p), first)
            self.assertEqual(send.call_count, 1)
            args = send.call_args.kwargs
            self.assertEqual(args["params"], {"conferenceDataVersion": 1, "sendUpdates": "all"})
            self.assertEqual(args["json"]["attendees"], [{"email": "ana@example.invalid"}])
    def test_uncertain_retry_only_reads(self):
        p = self.event()
        with patch.object(a.requests, "post", side_effect=a.requests.Timeout), patch.object(a.requests, "get", return_value=SimpleNamespace(ok=False)):
            with self.assertRaises(ValueError): a.create_event(p)
            self.assertEqual(self.rows[p["id"]]["status"], "uncertain")
            with patch.object(a.requests, "post") as post:
                with self.assertRaises(ValueError): a.create_event(p)
                post.assert_not_called()
    def test_missing_contact_never_sends(self):
        p = self.event(); p["contact_ids"] = ["missing"]
        with self.assertRaises(ValueError): a.create_event(p)
        self.assertFalse(self.rows)
    def test_naive_or_past_date_rejected(self):
        for t in ["2030-01-01T10:00:00", "2020-01-01T10:00:00-03:00"]:
            p = self.event(); p["start"] = t
            with self.assertRaises(ValueError): a.create_event(p)
    def test_voice_requires_details(self):
        for phrase in ["Hacer un meet", "Hacer un meet con Ana", "Meet con Ana mañana", "Meet con desconocida mañana a las 18"]:
            with patch.object(a, "create_event") as create:
                self.assertTrue(a.voice_calendar(phrase, "b"*32).startswith("MESSAGE|0|"))
                create.assert_not_called()
    def test_voice_complete_and_pomodoro(self):
        with patch.object(a, "create_event") as create:
            self.assertEqual(a.voice_calendar("Hacer un meet con Ana mañana a las 18:30 durante 45 minutos", "b"*32), "MESSAGE|0|MEET CREADO")
            p = create.call_args.args[0]
            self.assertEqual(p["contact_ids"], ["ana-id"])
            self.assertIn("18:30:00-03:00", p["start"])
            self.assertIsNone(a.voice_calendar("Estudiar anatomía 45 minutos", "c"*32))
    def test_reminder_without_invitation(self):
        p = self.event(); p.update(kind="reminder", contact_ids=[])
        with patch.object(a.requests, "post", return_value=SimpleNamespace(ok=True, json=lambda: {})) as send:
            a.create_event(p)
            self.assertNotIn("attendees", send.call_args.kwargs["json"])
            self.assertNotIn("conferenceData", send.call_args.kwargs["json"])
    def test_exact_reported_reminder_and_variants(self):
        for phrase in ["Recordame repasar Anatomía mañana a las 18",
                       "Recuérdame repasar Anatomía mañana a las 18",
                       "Recordarme repasar Anatomía mañana a las 18",
                       "Crear un recordatorio para repasar Anatomía mañana a las 18",
                       "Avisame repasar Anatomía mañana a las 18"]:
            with self.subTest(phrase=phrase), patch.object(a, "create_event", return_value={}) as create:
                self.assertEqual(a.voice_calendar(phrase, "d"*32), "MESSAGE|0|RECORDATORIO CREADO")
                p = create.call_args.args[0]
                self.assertEqual(p["kind"], "reminder")
                self.assertEqual(p["title"], "repasar Anatomía")
                self.assertIn("T18:00:00-03:00", p["start"])
                self.assertEqual(p["contact_ids"], [])
    def test_morning_is_a_time_of_day_not_tomorrow(self):
        with patch.object(a, "create_event", return_value={}) as create:
            a.voice_calendar("Recordame repasar Anatomía hoy a las ocho de la mañana", "e"*32)
            self.assertTrue(create.call_args.args[0]["start"].startswith(datetime.now(a.TZ).date().isoformat()))
        with patch.object(a, "create_event") as create:
            self.assertEqual(a.voice_calendar("Recordame repasar a las ocho de la mañana", "e"*32), "MESSAGE|0|DECIME HOY O MANANA")
            create.assert_not_called()

    def test_meet_now_creates_conference_and_invites_saved_contact(self):
        moment = datetime(2030, 1, 2, 23, 59, 50, tzinfo=a.TZ)
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None): return moment.astimezone(tz)
        for index, (phrase, duration) in enumerate([
            ("Creá un Meet ahora con Ana", 45),
            ("Cree un Meet con Ana ahora", 45),
            ("Ahora creame un Meet con Ana", 45),
            ("Hacer un Meet ya con Ana", 45),
            ("Crear una reunión en este momento con Ana", 45),
            ("Crear un Meet ahora con Ana durante una hora", 60),
            ("Creá un Meet con Ana durante media hora ahora", 30),
            ("Crear un Meet ahora con Ana por favor", 45),
        ]):
            with self.subTest(phrase=phrase), patch.object(a, "datetime", Clock), patch.object(a.requests, "post", return_value=SimpleNamespace(ok=True, json=lambda: {"hangoutLink": "https://example.invalid/meet"})) as send:
                rid = f"{index:032x}"
                self.assertEqual(a.voice_calendar(phrase, rid), "MESSAGE|0|MEET CREADO")
                send.assert_called_once()
                args = send.call_args.kwargs
                self.assertEqual(args["params"], {"conferenceDataVersion": 1, "sendUpdates": "all"})
                body = args["json"]
                self.assertEqual(body["attendees"], [{"email": "ana@example.invalid"}])
                self.assertEqual(body["conferenceData"]["createRequest"]["requestId"], rid)
                self.assertEqual(datetime.fromisoformat(body["start"]["dateTime"]), moment)
                self.assertEqual(datetime.fromisoformat(body["end"]["dateTime"]), moment + timedelta(minutes=duration))
                self.assertEqual(body["reminders"]["overrides"], [{"method": "popup", "minutes": 0}])

    def test_immediate_retry_does_not_send_another_invitation(self):
        moment = datetime(2030, 1, 2, 18, 0, tzinfo=a.TZ)
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None): return moment.astimezone(tz)
        payload = self.event(); payload.pop("start"); payload["immediate"] = True
        with patch.object(a, "datetime", Clock), patch.object(a.requests, "post", return_value=SimpleNamespace(ok=True, json=lambda: {"hangoutLink": "https://example.invalid/meet"})) as send:
            result = a.create_event(payload)
            moment += timedelta(minutes=5)
            self.assertEqual(a.create_event(payload), result)
            send.assert_called_once()
            import json
            self.assertEqual(json.loads(self.rows[payload["id"]]["payload"])["start"], "2030-01-02T18:00:00-03:00")
            with self.assertRaises(ValueError): a.create_event({**payload, "duration": 60})

    def test_immediate_requires_a_single_contact_and_clear_time(self):
        self.contacts.append({"id": "luli-id", "alias": "luli", "email": "luli@example.invalid", "name": "Luli"})
        for phrase in ["Crear un Meet ahora", "Crear un Meet ahora con desconocida",
                       "Crear un Meet ahora con Ana y desconocida", "Crear un Meet ahora con Ana mañana",
                       "Crear un Meet ahora con Ana a las 18", "Crear un Meet ahora no con Ana",
                       "Crear un Meet ahora con Ana durante cero minutos"]:
            with self.subTest(phrase=phrase), patch.object(a, "create_event") as create:
                self.assertTrue(a.voice_calendar(phrase, "b"*32).startswith("MESSAGE|0|"))
                create.assert_not_called()

    def test_immediate_flag_is_explicit_and_only_for_meet(self):
        for value in ["true", 1, None]:
            with self.assertRaises(ValueError): a.validate_event({**self.event(), "immediate": value})
        with self.assertRaises(ValueError):
            a.validate_event({**self.event(), "kind": "reminder", "immediate": True})

    def test_two_people_receive_one_conference(self):
        self.contacts.append({"id":"luli-id","alias":"luli","email":"luli@example.invalid"})
        for i, phrase in enumerate(["Crear un Meet ahora con Ana y Luli", "Crear una reunión con Ana y Luli mañana a las 18", "Crear un Meet con Ana y con Luli ahora", "Crear un Meet ahora con Ana, Luli"]):
            with self.subTest(phrase=phrase), patch.object(a.requests,"post",return_value=SimpleNamespace(ok=True,json=lambda:{"hangoutLink":"https://example.invalid/meet"})) as send:
                self.assertEqual(a.voice_calendar(phrase,f"{i:032x}"),"MESSAGE|0|MEET CREADO")
                send.assert_called_once()
                self.assertEqual(send.call_args.kwargs["json"]["attendees"],[{"email":"ana@example.invalid"},{"email":"luli@example.invalid"}])
                self.assertEqual(send.call_args.kwargs["params"]["sendUpdates"],"all")

    def test_missing_second_contact_never_sends_partial_invitation(self):
        with patch.object(a,"create_event") as create:
            self.assertEqual(a.voice_calendar("Crear Meet ahora con Ana y desconocida","b"*32),"MESSAGE|0|REPETI CONTACTOS")
            create.assert_not_called()

    def test_duplicate_and_overlapping_aliases(self):
        self.contacts.append({"id":"ana-maria","alias":"ana maria","email":"am@example.invalid"})
        with patch.object(a,"create_event") as create:
            a.voice_calendar("Crear Meet ahora con Ana Maria","b"*32)
            self.assertEqual(create.call_args.args[0]["contact_ids"],["ana-maria"])
            a.voice_calendar("Crear Meet ahora con Ana y Ana","c"*32)
            self.assertEqual(create.call_args.args[0]["contact_ids"],["ana-id"])

if __name__ == "__main__": unittest.main()
