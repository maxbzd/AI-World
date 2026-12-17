import json
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from serve import State,Ticket,FIXTURE,check_request,valid_reflection
from local_weights import check_snapshot

def request():
    return {"model":"mind205-mock","messages":[{"role":"system","content":"schema"},{"role":"user","content":"A synthetic resident wants a quiet evening."}],
      "temperature":0.8,"max_tokens":3000,"response_format":{"type":"json_object"}}

class Lab(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"budget.sqlite"
    def session(self,fault=None):
        ticket=Ticket(self.db,2);self.addCleanup(ticket.db.close)
        return State("mind205-mock","x"*24,ticket,lambda:lambda *_:json.dumps(FIXTURE),fault)
    def post(self,s,d=None):return s.post(json.dumps(request() if d is None else d).encode())
    def test_request_shape(self):self.assertEqual(len(check_request(request(),"mind205-mock")),2)
    def test_malformed(self):self.assertEqual(self.session().post(b"{")[0],400)
    def test_wrong_model(self):self.assertEqual(self.post(self.session(),dict(request(),model="other"))[0],400)
    def test_bad_limit(self):self.assertEqual(self.post(self.session(),dict(request(),max_tokens=True))[0],400)
    def test_extra_options(self):self.assertEqual(self.post(self.session(),dict(request(),tools=[]))[0],400)
    def test_no_rubric(self):self.assertEqual(self.post(self.session(),dict(request(),rubric={}))[0],400)
    def test_wrong_roles(self):self.assertEqual(self.post(self.session(),dict(request(),messages=[]))[0],400)
    def test_retry_fails_closed(self):
        s=self.session();self.assertEqual(self.post(s)[0],200);self.assertEqual(self.post(s)[0],409)
    def test_cold_still_charged(self):
        s=self.session("cold");self.assertEqual(self.post(s)[0],503);self.assertEqual(self.post(s)[0],409)
    def test_persistent_budget(self):
        self.assertEqual([self.post(self.session())[0] for _ in range(3)],[200,200,429])
    def test_feedback_not_action(self):
        with self.assertRaises(ValueError):valid_reflection(json.dumps(dict(intent="buy",first_step="act",rationale="test",abstain=False)))
    def test_meta_no_text(self):
        s=self.session();self.post(s);self.assertNotIn("resident",json.dumps(s.meta));self.assertNotIn(s.token,json.dumps(s.meta))
    def test_invalid_intents(self):
        with self.assertRaises(ValueError):valid_reflection('{"thought":"ok","intents":[3]}')
    def test_one_shot_after_bad_output(self):
        s=self.session();s.factory=lambda:lambda *args:'{"not":"a game reflection"}'
        self.assertEqual(self.post(s)[0],422);self.assertEqual(self.post(s)[0],409)
    def test_no_snapshot_source(self):
        with self.assertRaises(ValueError):check_snapshot(Path(self.tmp.name))
if __name__=="__main__":unittest.main()
