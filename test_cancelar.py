import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import requests
import agenda as a

class CancelTests(unittest.TestCase):
    def test_cancel_and_retry_only_notifies_once(self):
        row={"kind":"meet","status":"created","result":"{}"}
        def store(op, **kw):
            if op=='get_action': return {"action":row}
            row.update(status=kw['status'],result=json.dumps(kw['result']))
        with patch.object(a,'store',side_effect=store),patch.object(a,'credentials',return_value=SimpleNamespace(token='test')),patch.object(a.requests,'delete',return_value=SimpleNamespace(status_code=204)) as send:
            a.cancel_event('a'*32);a.cancel_event('a'*32)
            send.assert_called_once()
            self.assertEqual(send.call_args.kwargs['params'],{'sendUpdates':'all'})
            self.assertEqual(row['status'],'cancelled')
    def test_no_known_action_no_google_request(self):
        with patch.object(a,'store',return_value={"action":None}),patch.object(a.requests,'delete') as send:
            with self.assertRaises(ValueError):a.cancel_event('a'*32)
            send.assert_not_called()
    def test_missing_on_google_and_reminder(self):
        for status in (404,410):
            with patch.object(a,'store',return_value={"action":{"kind":"reminder","status":"created","result":"{}"}}) as store,patch.object(a,'credentials',return_value=SimpleNamespace(token='test')),patch.object(a.requests,'delete',return_value=SimpleNamespace(status_code=status)) as send:
                a.cancel_event('a'*32)
                self.assertEqual(send.call_args.kwargs['params'],{'sendUpdates':'none'})
                self.assertEqual(store.call_args.kwargs['status'],'cancelled')
    def test_uncertain_result_and_rejection(self):
        for failure in (requests.Timeout(),None):
            with patch.object(a,'store',return_value={"action":{"kind":"meet","status":"created","result":"{}"}}) as store,patch.object(a,'credentials',return_value=SimpleNamespace(token='test')),patch.object(a.requests,'delete',side_effect=failure,return_value=SimpleNamespace(status_code=403)):
                with self.assertRaises(ValueError):a.cancel_event('a'*32)
                if failure:self.assertEqual(store.call_args.kwargs['status'],'cancel_uncertain')
                else:self.assertEqual(store.call_count,1)

if __name__=='__main__':unittest.main()
