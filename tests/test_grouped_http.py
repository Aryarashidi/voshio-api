"""Run both actual HTTP services with mock STT; optional public audio benchmark."""
import contextlib,hashlib,io,json,os,socket,struct,subprocess,sys,tempfile,time,uuid,wave
from pathlib import Path
import httpx

API=Path(__file__).resolve().parents[1]
PIPE=Path(os.environ.get("VOSHIO_PIPELINE_REPO",str(API.parent/"voshio-audio-pipline")))
FIX=PIPE/"verification_grouped_v2"
KEY="integration-api-not-production"; AUDIO_KEY="integration-audio-not-production"
def port():
    with socket.socket() as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def wav(rate=8000):
    b=io.BytesIO()
    with wave.open(b,"wb") as w:
        w.setparams((1,2,rate,0,"NONE","not compressed"));w.writeframes(struct.pack("<h",100)*rate)
    return b.getvalue()
def await_health(url,p):
    for _ in range(150):
        if p.poll() is not None:raise RuntimeError("Server exited")
        try:
            if httpx.get(url+"/health",timeout=1).status_code==200:return
        except httpx.HTTPError:pass
        time.sleep(.2)
    raise RuntimeError("Health timeout")
def upload(c,mid,files,manifest=None):
    data={"meeting_id":mid,"title":"Integration"}
    if manifest is not None:data["recording_manifest"]=json.dumps(manifest)
    return c.post("/v1/transcriptions",data=data,files=[("files",(n,b,"audio/wav")) for n,b in files])
def wait(c,jid,limit=900):
    start=time.monotonic()
    while time.monotonic()-start<limit:
        r=c.get("/v1/jobs/"+jid);r.raise_for_status();s=r.json()
        if s["status"] in ("succeeded","failed"):return s
        time.sleep(.5)
    raise RuntimeError("Job timeout")
def run():
    data=Path(tempfile.mkdtemp(prefix="voshio-integration-"));print("TEST_DATA",data,flush=True)
    pu,au=port(),port();worker_url=f"http://127.0.0.1:{pu}";api_url=f"http://127.0.0.1:{au}"
    env=dict(os.environ);env.update(AUDIO_INTERNAL_KEY=AUDIO_KEY,AUDIO_ENV_ROOT=os.environ["VOSHIO_PIPELINE_ENV_ROOT"],AUDIO_JOB_DIR=str(data/"worker"),DATA_DIR=str(data/"api"),MOCK_PROVIDERS="1",VOSHIO_API_KEY=KEY,AUDIO_PIPELINE_URL=worker_url)
    procs=[]
    with contextlib.ExitStack() as stack:
        try:
            for name,repo,module,n,url in [("worker",PIPE,"http_worker:app",pu,worker_url),("api",API,"app:app",au,api_url)]:
                log=stack.enter_context((data/(name+".log")).open("wb"))
                pr=subprocess.Popen([sys.executable,"-B","-m","uvicorn",module,"--host","127.0.0.1","--port",str(n)],cwd=repo,env=env,stdout=log,stderr=subprocess.STDOUT)
                procs.append(pr);await_health(url,pr)
            c=stack.enter_context(httpx.Client(base_url=api_url,headers={"X-API-Key":KEY},timeout=120,trust_env=False))
            w=stack.enter_context(httpx.Client(base_url=worker_url,headers={"X-Audio-Key":AUDIO_KEY},timeout=120,trust_env=False))
            assert httpx.get(worker_url+"/internal/v1/audio-jobs/"+uuid.uuid4().hex).status_code==401
            assert c.get("/v1/jobs/unknown").status_code==404
            # Existing request/response contract: one file, multiple sequential files, minutes, duplicate.
            result_keys=None
            for mid,fs,dur in [("single",[("one.wav",wav())],1),("sequential",[("one.wav",wav()),("two.wav",wav(16000))],2)]:
                r=upload(c,mid,fs);assert r.status_code==202,r.text
                body=r.json();jid=body["job_id"];result_keys=set(body)
                s=wait(c,jid);assert s["status"]=="succeeded" and abs(s["duration_seconds"]-dur)<.01,s
                assert c.get("/v1/transcriptions/"+jid+"/result").status_code==200
                assert w.get("/internal/v1/audio-jobs/"+jid).status_code==404
                m=c.post("/v1/transcriptions/"+jid+"/minutes",json={"profile":{}});assert m.status_code==202
                assert wait(c,m.json()["job_id"])["status"]=="succeeded"
                assert upload(c,mid,fs).status_code==409
            one={"devices":[{"device_id":"one","file_indices":[0,1]}]}
            r=upload(c,"explicit-sequential",[("a.wav",wav()),("b.wav",wav())],one);assert r.status_code==202 and set(r.json())==result_keys
            assert abs(wait(c,r.json()["job_id"])["duration_seconds"]-2)<.01
            for invalid in [{"devices":[]},{"devices":[{"device_id":"x","file_indices":[0,0]}]},{"devices":[{"device_id":"x","file_indices":[0]},{"device_id":"x","file_indices":[1]}]},{"devices":[{"device_id":"x","file_indices":[True,1]}]}]:
                assert upload(c,uuid.uuid4().hex,[("a.wav",wav()),("b.wav",wav())],invalid).status_code==422
            print("PASS legacy 1-file, multi-file, explicit sequential, minutes, duplicate, manifest validation, worker auth",flush=True)
            # Failure must not call STT or silently concatenate.
            groups={"devices":[{"device_id":"a","file_indices":[0]},{"device_id":"b","file_indices":[1]}]}
            r=upload(c,"invalid-audio",[("a.wav",b"invalid"),("b.wav",b"invalid")],groups);assert r.status_code==202
            jid=r.json()["job_id"];s=wait(c,jid);assert s["status"]=="failed",s
            assert not (data/"api"/"jobs"/jid/"transcript.json").exists()
            assert w.get("/internal/v1/audio-jobs/"+jid+"/result").status_code==409
            assert c.post("/v1/jobs/"+jid+"/retry",json={"confirm_possible_duplicate_charge":True}).status_code==202
            assert wait(c,jid)["status"]=="failed"
            print("PASS invalid audio fails closed, worker rejection, existing retry",flush=True)
            if os.environ.get("VOSHIO_TEST_REAL")=="1":
                fixture=FIX/"gap_three";manifest=json.loads((fixture/"manifest.json").read_text("utf-8"));files=[];devices=[]
                for d in manifest["devices"]:
                    ix=[]
                    for name in d["files"]:
                        ix.append(len(files));files.append((name,(fixture/name).read_bytes()))
                    devices.append({"device_id":d["device_id"],"file_indices":ix})
                r=upload(c,"real-grouped",files,{"devices":devices});assert r.status_code==202,r.text
                jid=r.json()["job_id"];s=wait(c,jid);assert s["status"]=="succeeded",s
                assert abs(s["duration_seconds"]-363.748375)<.1,s
                info=w.get("/internal/v1/audio-jobs/"+jid).json();out=data/"api"/"jobs"/jid/"grouped.flac"
                assert hashlib.sha256(out.read_bytes()).hexdigest()==info["output_sha256"]
                coverage=w.get("/internal/v1/audio-jobs/"+jid+"/coverage").json()
                assert any(len(x["devices"])==1 and x["end_seconds"]-x["start_seconds"]>59 for x in coverage["coverage"])
                result=c.get("/v1/transcriptions/"+jid+"/result").json();assert result["turns"] and result["duration_seconds"]==s["duration_seconds"]
                m=c.post("/v1/transcriptions/"+jid+"/minutes",json={"profile":{}});assert m.status_code==202 and wait(c,m.json()["job_id"])["status"]=="succeeded"
                print("PASS real 3 phones / 5 segments / 60-second gap through HTTP API -> pipeline -> FLAC -> mock STT -> mock minutes",s["duration_seconds"],info["output_sha256"],flush=True)
            print("ALL INTEGRATION TESTS PASSED",flush=True)
        finally:
            for p in reversed(procs):
                if p.poll() is None:p.terminate()
                p.wait(timeout=30)
if __name__=="__main__":run()
