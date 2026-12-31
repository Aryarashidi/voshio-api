"""Offline real-HTTP test, no provider credentials or production data."""
import os,sys,time,tempfile,subprocess,json,urllib.request,urllib.error,io,wave,struct,uuid,socket
from pathlib import Path
KEY="mock-test-key-not-production"
DATA=Path(tempfile.mkdtemp(prefix="voshio-http-smoke-"))
os.environ.update(MOCK_PROVIDERS="1",VOSHIO_API_KEY=KEY,DATA_DIR=str(DATA))
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0));PORT=sock.getsockname()[1]
BASE=f"http://127.0.0.1:{PORT}"
def req(path,method="GET",payload=None,ctype=None,auth=True):
    headers={"X-API-Key":KEY} if auth else {}
    if isinstance(payload,dict):payload=json.dumps(payload).encode();ctype="application/json"
    if ctype:headers["Content-Type"]=ctype
    r=urllib.request.Request(BASE+path,data=payload,method=method,headers=headers)
    try:
        with urllib.request.urlopen(r,timeout=10) as f:return f.status,json.loads(f.read())
    except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
def audio(rate):
    b=io.BytesIO()
    with wave.open(b,"wb") as w:
        w.setparams((1,2,rate,0,"NONE","not compressed"));w.writeframes(struct.pack("<h",100)*rate)
    return b.getvalue()
def upload(mid,files):
    sep=uuid.uuid4().hex; parts=[]
    for k,v in (("meeting_id",mid),("title","Mock test")):
        parts.append(f'--{sep}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for name,value in files:
        parts.extend([f'--{sep}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\nContent-Type: audio/wav\r\n\r\n'.encode(),value,b"\r\n"])
    parts.append(f'--{sep}--\r\n'.encode())
    return req("/v1/transcriptions","POST",b"".join(parts),"multipart/form-data; boundary="+sep)
def wait(jid):
    for _ in range(120):
        s,d=req("/v1/jobs/"+jid); assert s==200,(s,d)
        if d["status"] in ("failed","succeeded"):return d
        time.sleep(.1)
    raise RuntimeError("job timeout")
def count_handles(pid):
    if os.name!="nt":return len(list(Path(f"/proc/{pid}/fd").iterdir()))
    import ctypes
    from ctypes import wintypes
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.OpenProcess.restype=wintypes.HANDLE
    k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    k.GetProcessHandleCount.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
    k.CloseHandle.argtypes=[wintypes.HANDLE]
    h=k.OpenProcess(0x1000,False,pid);count=wintypes.DWORD()
    if not h:raise OSError(ctypes.get_last_error())
    try:
        if not k.GetProcessHandleCount(h,ctypes.byref(count)):raise OSError(ctypes.get_last_error())
        return count.value
    finally:k.CloseHandle(h)
proc=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port",str(PORT)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try:
            s,d=req("/health",auth=False)
            if s==200:break
        except (OSError,ValueError):time.sleep(.1)
    else:raise RuntimeError("health timeout")
    assert d["mock_providers"]
    assert req("/openapi.json",auth=False)[1]["info"]["version"]=="1.1.0"
    assert req("/v1/jobs/123",auth=False)[0]==401
    s,d=upload("mock-1",[("a.wav",audio(8000)),("b.wav",audio(16000))]);assert s==202,(s,d)
    j=d["job_id"];assert d["file_count"]==2
    state=wait(j);assert state["status"]=="succeeded" and abs(state["duration_seconds"]-2)<.01,state
    assert req("/v1/transcriptions/"+j+"/result")[1]["turns"][0]["id"]=="T001"
    assert req("/v1/meetings/mock-1/transcription")[1]["id"]==j
    assert req("/v1/transcriptions/"+j+"/minutes","POST",{"instruction":"not allowed"})[0]==422
    for profile in [{"name":"test-user","roles":["CEO"],"priorities":["risks"]},{}]:
        s,d=req("/v1/transcriptions/"+j+"/minutes","POST",{"profile":profile});assert s==202,(s,d)
        k=d["job_id"];assert wait(k)["status"]=="succeeded";assert req("/v1/minutes/"+k+"/result")[1]["markdown"]
    assert upload("mock-1",[("a.wav",audio(8000))])[0]==409
    s,d=upload("mock-bad",[("bad.wav",b"not audio")]);assert s==202
    k=d["job_id"];assert wait(k)["status"]=="failed";assert req("/v1/jobs/"+k+"/retry","POST",{})[0]==422
    assert req("/v1/jobs/"+k+"/retry","POST",{"confirm_possible_duplicate_charge":True})[0]==202
    assert wait(k)["status"]=="failed"
    logs=(DATA/"events.jsonl").read_text();assert "http_request" in logs and "upload_accepted" in logs and "retry_requested" in logs
    assert KEY not in logs and "test-user" not in logs
    baseline=count_handles(proc.pid)
    for _ in range(500):
        assert req("/v1/jobs/"+j)[0]==200
    after=count_handles(proc.pid)
    assert after<=baseline+5,(baseline,after)
    print("PASS: real mock HTTP, auth, version, merge, queue, transcript, two minutes, validation, duplicate, retry, sanitized logs, 500 status checks; FDs",baseline,"->",after)
finally:
    proc.terminate();proc.wait(timeout=15)

