"""All SDK HTTP requests terminate in this process. No sockets, no credentials, no creation API."""
import io
import json
import socket
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import requests
from requests.adapters import HTTPAdapter
from transport235 import BASE, CAP, RECEIPT, STATE, Journal, Stop, Transport, digest, obj

REF = "synthetic/ai-world-244"
SCRIPT = b"print('offline only')\n"
SHA = digest(SCRIPT)
MODEL = "synthetic/qwen/transformers/test/1"
def data(value):
    return json.dumps(value, separators=(",",":")).encode()


class Tap(HTTPAdapter):
    def __init__(self, fn):
        super().__init__(max_retries=0)
        self.fn, self.seen = fn, []
    def send(self, req, **kwargs):
        self.seen.append((req, kwargs))
        code, body, headers = self.fn(req)
        res = requests.Response()
        res.status_code, res.raw, res.url, res.request = code, io.BytesIO(body), req.url, req
        res.headers.update(headers)
        return res


class Cases(unittest.TestCase):
    def setUp(self):
        net = patch.object(socket.socket, "connect", side_effect=AssertionError("no sockets"))
        net.start()
        self.addCleanup(net.stop)
        s = requests.Session()
        self.addCleanup(s.close)
        self.files = {STATE: data({"status":"complete","primary":[{"case_id":"x","raw_text":"сырой"}],
                                  "resources":{"cpu_seconds":0}})}
        self.files[RECEIPT] = data({"schema":1, "status":"complete","runner_sha256":SHA,
                                   "state_bytes":len(self.files[STATE]),"state_sha256":digest(self.files[STATE])})
        self.rpc = {
          "GetKernel":{"metadata":{"ref":REF,"currentVersionNumber":1,"isPrivate":True},
                       "blob":{"slug":REF,"source":SCRIPT.decode()}},
          "GetKernelSessionStatus":{"status":"COMPLETE"},
          "ListKernelSessionOutput":{"files":[{"fileName":n,"url":"https://storage.googleapis.com/bucket/"+n} for n in CAP]},
          "GetAcceleratorQuotaStatistics":{"gpuQuota":{"isPayToScaleEnabled":False,"totalTimeAllowed":"7200s",
                                                      "timeUsed":"10.100s","timeReserved":"200.800s"}}}
        self.code = 200
        def service(req):
            method = req.url.removeprefix(BASE)
            self.assertIn(method, self.rpc)
            return self.code, data(self.rpc[method]), {"Content-Type":"application/json"}
        self.tap = Tap(service)
        s.mount("https://", self.tap)
        self.c = Transport(s)
        self.dl_taps=[]
        self.hashes = {n:digest(v) for n,v in self.files.items()}

    def dl(self):
        s = requests.Session()
        def get(req):
            self.assertNotIn("Authorization", req.headers)
            self.assertNotIn("Cookie", req.headers)
            self.assertEqual(req.method, "GET")
            return 200,self.files[req.url.split("bucket/")[1]],{}
        t = Tap(get)
        self.dl_taps.append(t)
        s.mount("https://",t)
        return s

    def outputs(self):
        return self.c.results(REF,1,SHA,self.hashes,make_session=self.dl)

    def test_real_serialization(self):
        raw = self.c.review_private(REF,SCRIPT,SHA,MODEL,1700)
        self.assertEqual(self.c.prepared_private(REF,SCRIPT,SHA,MODEL,1700,digest(raw)), raw)
        b = obj(raw)
        self.assertEqual(b["sessionTimeoutSeconds"],1700)
        self.assertIs(b["isPrivate"], True)
        self.assertIs(b["enableInternet"],False)
        self.assertEqual(b["text"].encode(),SCRIPT)
        self.assertEqual(b["modelDataSources"],[MODEL])
        self.assertNotIn("id",b)
        self.assertEqual(self.tap.seen,[])

    def test_package_bindings(self):
        ok = digest(self.c.review_private(REF,SCRIPT,SHA,MODEL,1700))
        for args in [(REF,SCRIPT,SHA,MODEL,1699),(REF+"-b",SCRIPT,SHA,MODEL,1700),
                     (REF,SCRIPT+b"1",SHA,MODEL,1700),(REF,SCRIPT,SHA,MODEL[:-1]+"2",1700),
                     (REF,SCRIPT,SHA,MODEL,True),(REF,SCRIPT,SHA,MODEL[:-2],1700),(REF,SCRIPT,SHA,MODEL,1801)]:
            with self.subTest(args=args), self.assertRaises(Stop): self.c.prepared_private(*args,ok)
        self.assertFalse(self.tap.seen)

    def test_mutations_unconditionally_refused(self):
        # No save_kernel, create_kernel_session or cancellation method is invoked by the suite.
        for op in ["SaveKernel","CreateKernelSession","CancelKernelSession","DeleteKernel","DownloadKernelOutputZip"]:
            with self.assertRaises(Stop): self.c.call("kernels.KernelsApiService",op,None,None)
        self.assertFalse(self.tap.seen)

    def test_identity_wire(self):
        result = self.c.identity(REF,1,SHA)
        self.assertIsNone(result["session_id"])
        req, kwargs = self.tap.seen[-1]
        self.assertEqual(req.url, BASE+"GetKernel")
        self.assertEqual(obj(req.body), {"userName":"synthetic","kernelSlug":"ai-world-244","versionLabel":"v1"})
        self.assertFalse(kwargs.get("allow_redirects",False))
        self.assertTrue(kwargs["stream"])

    def test_identity_substitutions(self):
        r = self.rpc["GetKernel"]
        for key, value in [("ref","other/x"),("currentVersionNumber",True),("currentVersionNumber",2),
                           ("isPrivate",False),("isPrivate",None)]:
            with patch.dict(r["metadata"],{key:value}), self.assertRaises(Stop): self.c.identity(REF,1,SHA)
        for key, value in [("slug","other/x"),("source","else")]:
            with patch.dict(r["blob"],{key:value}), self.assertRaises(Stop): self.c.identity(REF,1,SHA)

    def test_immutable_version(self):
        for v in [None,True,0,-1,"1"]:
            with self.assertRaises(Stop): self.c.status(REF,v)
        self.assertFalse(self.tap.seen)

    def test_quota_not_price(self):
        x = self.c.quota()
        self.assertEqual(x["remaining_seconds_floor"],6989)
        self.assertFalse(x["price_verified"])
        self.assertFalse(x["launch_allowed"])
        self.assertEqual(obj(self.tap.seen[0][0].body),{})

    def test_missing_quota_not_zero(self):
        for key in list(self.rpc["GetAcceleratorQuotaStatistics"]["gpuQuota"]):
            q = self.rpc["GetAcceleratorQuotaStatistics"]["gpuQuota"].copy()
            del q[key]
            with patch.dict(self.rpc,{"GetAcceleratorQuotaStatistics":{"gpuQuota":q}}), self.assertRaises(Stop): self.c.quota()

    def test_unknown_paid_quota_shapes(self):
        q = self.rpc["GetAcceleratorQuotaStatistics"]["gpuQuota"]
        for k,v in [("timeUsed",1),("timeReserved","-1s"),("timeUsed","100000s"),
                    ("timeUsed","NaN"),("isPayToScaleEnabled",True),("isPayToScaleEnabled",0)]:
            with patch.dict(q,{k:v}), self.assertRaises(Stop): self.c.quota()

    def test_errors_no_retry(self):
        for code in [301,401,403,404,429,500,503]:
            self.code = code
            before=len(self.tap.seen)
            with self.assertRaises(Stop): self.c.status(REF,1)
            self.assertEqual(len(self.tap.seen),before+1)

    def test_status_missing_or_unknown(self):
        for x in [{},{"status":"UNKNOWN"},{"status":"COMPLETE","failureMessage":"bad"}]:
            with patch.dict(self.rpc,{"GetKernelSessionStatus":x}), self.assertRaises(Stop): self.c.status(REF,1)

    def test_cancel_needs_separate_specific_witness(self):
        valid = {"ref":REF,"version":1,"source_sha256":SHA,"session_id":31001}
        self.assertEqual(obj(self.c.prepared_cancel(REF,1,SHA,valid)),{"kernelSessionId":31001})
        for bad in [None,{"kernelId":31001,"versionNumber":1},dict(valid,ref="other/x"),dict(valid,version=True),
                    dict(valid,source_sha256="0"*64), dict(valid,session_id=0),dict(valid,session_id=True)]:
            with self.assertRaises(Stop): self.c.prepared_cancel(REF,1,SHA,bad)
        self.assertTrue(all(x[0].url==BASE+"GetKernel" for x in self.tap.seen))

    def test_results_real_wire_and_jsonl(self):
        v,j,m = self.outputs()
        self.assertEqual(v,self.files)
        self.assertEqual(json.loads(j)["raw_text"],"сырой")
        self.assertEqual(m, {"cpu_seconds":0})
        q=obj(self.tap.seen[-1][0].body)
        self.assertEqual((q["versionLabel"],q["pageSize"]),("v1",3))
        self.assertEqual(len(self.dl_taps),2)

    def test_result_redirect_and_encoding(self):
        def bad_dl():
            s=requests.Session()
            s.mount("https://",Tap(lambda req:(302,b"",{"Location":"https://not-a-target.invalid"})))
            return s
        with self.assertRaises(Stop): self.c.results(REF,1,SHA,self.hashes,make_session=bad_dl)
        for name in [STATE,RECEIPT]:
            with patch.dict(self.files,{name:b"0"*(CAP[name]+1)}), self.assertRaises(Stop): self.outputs()

    def test_unbound_downloads(self):
        entry=self.rpc["ListKernelSessionOutput"]["files"][0]
        for dest in ["http://storage.googleapis.com/a","https://storage.googleapis.com.other.invalid/a",
                     "https://user@storage.googleapis.com/a","https://storage.googleapis.com:444/a",
                     "https://example.test/a","https://storage.googleapis.com/a#b"]:
            with patch.dict(entry,{"url":dest}), self.assertRaises(Stop): self.outputs()
        self.assertFalse(self.dl_taps)

    def test_selection_and_hashes(self):
        lst=self.rpc["ListKernelSessionOutput"]; fs=lst["files"]
        for patch_ in [{"nextPageToken":"next"},{"files":fs[:1]},{"files":[fs[0],fs[0]]},
                       {"files":fs+[fs[0]]},{"files":[fs[0],{"fileName":"../state.json"}]}]:
            with patch.dict(lst,patch_),self.assertRaises(Stop): self.outputs()
        with patch.dict(self.hashes,{STATE:"0"*64}), self.assertRaises(Stop): self.outputs()
        with patch.dict(self.rpc["GetKernelSessionStatus"],{"status":"RUNNING"}),self.assertRaises(Stop): self.outputs()

    def test_receipt_binding(self):
        for change in [{"schema":True},{"state_bytes":0},{"state_sha256":"0"*64},
                       {"runner_sha256":"0"*64},{"status":"different"}]:
            wrong=data({**obj(self.files[RECEIPT]),**change})
            with patch.dict(self.files,{RECEIPT:wrong}),patch.dict(self.hashes,{RECEIPT:digest(wrong)}),self.assertRaises(Stop):
                self.outputs()

    def test_malformed_rows(self):
        for rows in [[{}],[{"case_id":"x"}]*13,["x"],[{"case_id":"same"}]*2]:
            st=data({**obj(self.files[STATE]),"primary":rows})
            rc=data({**obj(self.files[RECEIPT]),"state_sha256":digest(st),"state_bytes":len(st)})
            with patch.dict(self.files,{STATE:st,RECEIPT:rc}),patch.dict(self.hashes,{STATE:digest(st),RECEIPT:digest(rc)}),self.assertRaises(Stop):
                self.outputs()

    def test_restarts_and_single_intent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"journal.sqlite"
            def one(_):
                try: Journal(path).reserve(REF,SHA,"b"*64,"c"*64,"d"*64,"e"*40);return 1
                except Stop:return 0
            with ThreadPoolExecutor(max_workers=8) as pool:
                self.assertEqual(sum(pool.map(one,range(24))),1)
            with self.assertRaises(Stop): Journal(path).reserve(REF+"-new","b"*64,"d"*64,"e"*64,"f"*64,"a"*40)
            with self.assertRaises(Stop): Journal(path).reconcile(self.c,None)
            with patch.object(self.tap,"send",side_effect=requests.Timeout), self.assertRaises(Stop):
                Journal(path).reconcile(self.c,1)
            result=Journal(path).reconcile(self.c,1)
            self.assertFalse(result["resubmitted"])
            self.assertIsNone(result["session_id"])
            self.assertEqual(result["status"],"COMPLETE")
            self.assertTrue(all(r.url.rsplit("/",1)[1] in {"GetKernel","GetKernelSessionStatus"} for r,k in self.tap.seen))

    def test_save_receipt_not_session(self):
        raw={"ref":REF,"versionNumber":1,"kernelId":2345}
        self.assertEqual(self.c.saved_version(data(raw),REF)["session_id"],None)
        for d in [{"ref":"other/wave"},{"versionNumber":True},{"kernelId":None},
                  {"error":"service error"},{"invalidModelSources":[MODEL]}]:
            with self.assertRaises(Stop): self.c.saved_version(data({**raw,**d}),REF)

    def test_save_accepts_official_sdk_wire_receipts(self):
        from kagglesdk.kernels.types.kernels_api_service import ApiSaveKernelResponse
        want={"ref":REF,"version":1,"kernel_id":2345,"session_id":None}
        for defaults in (False, True):
            sdk=ApiSaveKernelResponse.from_dict({"ref":REF,"versionNumber":1,"kernelId":2345})
            self.assertEqual(self.c.saved_version(sdk.to_json(ignore_defaults=not defaults).encode(),REF),want)
        with_url={"ref":REF,"versionNumber":1,"kernelId":2345,"url":f"https://www.kaggle.com/code/{REF}"}
        self.assertEqual(self.c.saved_version(data(with_url), REF), want)
        self.assertFalse(self.tap.seen)

    def test_save_rejects_contradictory_or_unknown_envelopes(self):
        valid={"ref":REF,"versionNumber":1,"kernelId":2345}
        failures=[{"code":7,"message":"failure"},{"code":0},{"message":""},{"status":"success"},
                  {"kernelSessionId":2345},{"details":[]},{"unrecognized":None},{"error":False},{"error":{}},
                  {"invalidTags":{}},{"invalidDatasetSources":""},{"invalidKernelSources":None},
                  {"invalidCompetitionSources":False},{"invalidModelSources":["bad"]},
                  {"url":"https://www.kaggle.com/code/other/notebook"},{"url":[]}]
        for fields in failures:
            with self.subTest(fields=fields), self.assertRaisesRegex(Stop,"reconcile only"):
                self.c.saved_version(data({**valid,**fields}),REF)
        self.assertFalse(self.tap.seen)

    def test_save_rejects_malformed_and_partial_receipts(self):
        valid={"ref":REF,"versionNumber":1,"kernelId":2345}
        raw=[data({k:v for k,v in valid.items() if k!=missing}) for missing in valid]
        raw += [b"", b"{}", b"[]", b"\xff", b"{"*32769, b'{"versionNumber":1,"versionNumber":2}', None]
        for value in raw:
            with self.subTest(sample=repr(value)[:100]), self.assertRaisesRegex(Stop,"reconcile only"):
                self.c.saved_version(value,REF)
        self.assertFalse(self.tap.seen)

    def test_contradictory_save_receipt_keeps_single_intent(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"intent.db"
            Journal(path).reserve(REF,SHA,"b"*64,"c"*64,"d"*64,"e"*40)
            with self.assertRaisesRegex(Stop,"reconcile only"):
                self.c.saved_version(data({"ref":REF,"versionNumber":1,"kernelId":2345,
                                           "code":7,"message":"failure"}),REF)
            # Reopen journal as a new operator would: a contradictory response did not
            # clear the reservation and cannot supply the version for reconciliation.
            with self.assertRaises(Stop):
                Journal(path).reserve(REF,SHA,"b"*64,"c"*64,"d"*64,"e"*40)
            with self.assertRaises(Stop):
                Journal(path).reconcile(self.c,None)
            self.assertEqual(self.tap.seen,[])

    def test_no_compressed_or_truncated_indeterminate_outputs(self):
        def doomed(header):
            def dl():
                s=requests.Session()
                s.mount("https://",Tap(lambda req:(200,b"{}",header)))
                return s
            with self.assertRaises(Stop): self.c.results(REF,1,SHA,self.hashes,make_session=dl)
        for header in [{"Content-Encoding":"gzip"},{"Content-Length":"10000000000000000000"},
                       {"Content-Length":"-1"}]: doomed(header)

    def test_journal_requires_identity_and_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(Stop):
                Journal(Path(d)/"intent.db").reserve(REF,SHA,"","a"*64,"b"*64,"e"*40)
            with self.assertRaises(Stop):
                Journal(":memory:").reserve(REF,SHA,"a"*64,"a"*64,"b"*64,"e"*40)

    def test_duplicate_keys_and_nonfinite(self):
        for b in [b'{"x":1,"x":2}',b'{"x":Infinity}',b'{"x":NaN}',b'{"x":1e999}']:
            with self.assertRaises(Stop): obj(b)

if __name__ == "__main__":
    unittest.main()
