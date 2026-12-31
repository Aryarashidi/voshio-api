import os, tempfile, time, io, wave, struct
from pathlib import Path
from fastapi.testclient import TestClient
os.environ["MOCK_PROVIDERS"]="1"
os.environ["VOSHIO_API_KEY"]="test-key-not-for-production"
os.environ["DATA_DIR"]=tempfile.mkdtemp(prefix="voshio-test-")
from app import app, DATA, BASE, PERSONAL
HEAD={"X-API-Key":os.environ["VOSHIO_API_KEY"]}
def audio(rate=8000):
    b=io.BytesIO()
    with wave.open(b,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate)
        w.writeframes(struct.pack("<h",100)*rate)
    return b.getvalue()
def wait(c,jid):
    for i in range(120):
        r=c.get("/v1/jobs/"+jid,headers=HEAD)
        assert r.status_code==200
        d=r.json()
        if d["status"] in ("failed","succeeded"):return d
        time.sleep(.1)
    raise RuntimeError("Timeout")
def test_flow():
    with TestClient(app) as c:
        assert c.get("/health").json()["mock_providers"]
        assert c.get("/v1/jobs/123").status_code==401
        import json
        manifest={"devices":[{"device_id":"a","file_indices":[0]},{"device_id":"b","file_indices":[1]}]}
        r=c.post("/v1/transcriptions",headers=HEAD,data={"meeting_id":"disabled-grouped","title":"x","recording_manifest":json.dumps(manifest)},files=[("files",("a.wav",audio(),"audio/wav")),("files",("b.wav",audio(),"audio/wav"))])
        assert r.status_code==503,r.text
        assert c.get("/v1/meetings/disabled-grouped/transcription",headers=HEAD).status_code==404
        r=c.post("/v1/transcriptions",headers=HEAD,data={"meeting_id":"meeting-1","title":"جلسه"},files=[("files",("a.wav",audio(),"audio/wav")),("files",("b.wav",audio(16000),"audio/wav"))])
        assert r.status_code==202,r.text
        x=r.json();jid=x["job_id"];assert x["file_count"]==2
        status=wait(c,jid);assert status["status"]=="succeeded",status
        assert status["progress"]==100
        assert abs(status["duration_seconds"]-2)<.01
        assert (DATA/"jobs"/jid/"merged.flac").exists()
        trans=c.get(f"/v1/transcriptions/{jid}/result",headers=HEAD).json()
        assert trans["turns"][0]["id"]=="T001" and trans["speakers"]
        assert c.get("/v1/meetings/meeting-1/transcription",headers=HEAD).json()["id"]==jid
        assert c.post(f"/v1/transcriptions/{jid}/minutes",headers=HEAD,json={"instruction":"bad"}).status_code==422
        for profile in [{"name":"حامد","roles":["مدیرعامل"],"priorities":["ریسک‌ها"]},{}]:
            r=c.post(f"/v1/transcriptions/{jid}/minutes",headers=HEAD,json={"profile":profile})
            assert r.status_code==202,r.text
            m=r.json()["job_id"]
            s=wait(c,m);assert s["status"]=="succeeded",s
            result=c.get(f"/v1/minutes/{m}/result",headers=HEAD).json()
            assert result["markdown"] and result["transcript_job_id"]==jid
        assert c.post("/v1/transcriptions",headers=HEAD,data={"meeting_id":"meeting-1","title":"x"},files=[("files",("a.wav",audio(),"audio/wav"))]).status_code==409
        r=c.post("/v1/transcriptions",headers=HEAD,data={"meeting_id":"bad","title":"invalid"},files=[("files",("bad.wav",b"not audio","audio/wav"))])
        assert r.status_code==202
        s=wait(c,r.json()["job_id"]);assert s["status"]=="failed" and s["error_code"]
        assert c.post(f"/v1/jobs/{r.json()['job_id']}/retry",headers=HEAD,json={}).status_code==422
        assert c.post(f"/v1/jobs/{r.json()['job_id']}/retry",headers=HEAD,json={"confirm_possible_duplicate_charge":True}).status_code==202
        assert wait(c,r.json()["job_id"])["status"]=="failed"
        logs=(DATA/"events.jsonl").read_text()
        assert "http_request" in logs and "upload_accepted" in logs and "retry_requested" in logs
        assert HEAD["X-API-Key"] not in logs and "حامد" not in logs
        assert "Baseline v3" in BASE and "Extract first, personalize second" in PERSONAL
if __name__=="__main__":
    test_flow()
    print("PASS: auth, multipart merge, queue/status, transcript, two independent minutes jobs, profile validation, duplicate prevention, error reporting")
