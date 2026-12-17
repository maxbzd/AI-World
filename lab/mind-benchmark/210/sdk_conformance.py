"""Run the real generated Kaggle SDK over local transport, never KaggleHttpClient."""
import json
from pathlib import Path
import tempfile

from operator210 import (KaggleClient, LocalProtocol, Stop, Ticket, canonical,
                         decode, digest, output_files, source_bytes, require)

METHODS = {
    "SaveKernel": "save_kernel",
    "GetKernel": "get_kernel",
    "GetKernelSessionStatus": "get_kernel_session_status",
    "ListKernelSessionOutput": "list_kernel_session_output",
    "CancelKernelSession": "cancel_kernel_session"
}

class SdkOfflineClient(KaggleClient):
    def rpc(self, op, payload):
        require(type(self.transport) is LocalProtocol, "live SDK disabled")
        import kagglesdk
        from kagglesdk.kernels.services.kernels_api_service import KernelsApiClient
        from kagglesdk.kernels.types import kernels_api_service as spec
        require(kagglesdk.__version__=="0.1.40","unreviewed SDK")
        request_type=getattr(spec,"Api"+op+"Request")
        typed=request_type.from_dict(payload)
        require(typed.to_dict()==payload, "lossy SDK request serialization")
        local=self.transport
        class RpcBoundary:
            def call(self, service, rpc, request, response_cls):
                # No hostname, HTTP client, auth or remote download function.
                response=local.call(service,rpc,request.to_json().encode())
                return response_cls.from_json(response)
        service=KernelsApiClient(RpcBoundary())
        response=getattr(service,METHODS[op])(typed)
        return response.to_dict()

def main():
    ticket=Ticket()
    with tempfile.TemporaryDirectory() as d:
        s=LocalProtocol(Path(d),ticket.job_key)
        c=SdkOfflineClient(s)
        saved=c.push(ticket,20)
        assert saved["versionNumber"]==1
        c.identity(1,digest(source_bytes(ticket.job_key)))
        assert c.status(1)=="COMPLETE"
        r=c.fetch(1,{k:digest(v) for k,v in output_files(ticket.job_key).items()}, ticket.job_key)
        assert r["rules_rows"]==3 and not r["launch_authorization"]
        c.cancel(1,s.binding())
        assert len(s.calls)==5
        print(json.dumps({"official_sdk":"0.1.40","serialized_calls":s.calls,
                          "mock_reports":1,"sdk_http_client_instantiated":False,"external_requests":0}))
if __name__=="__main__":
    main()
