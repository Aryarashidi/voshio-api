"""Speaker review regression: authenticated clip, explicit skip, snapshot, merge and legacy."""
import os,sys,tempfile,time,io,wave,struct,json,math,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.update(MOCK_PROVIDERS="1",VOSHIO_API_KEY="speaker-test-key-not-production",DATA_DIR=tempfile.mkdtemp(prefix="voshio-speakers-"))
from fastapi.testclient import TestClient
import app as api
import speaker_review
H={"X-API-Key":os.environ["VOSHIO_API_KEY"]}
def wav(seconds=20,rate=16000,hz=440):
    b=io.BytesIO()
    with wave.open(b,"wb") as w:
        w.setparams((1,2,rate,0,"NONE","not compressed"))
        w.writeframes(b"".join(struct.pack("<h",int(6000*math.sin(2*math.pi*hz*i/rate))) for i in range(rate*seconds)))
    return b.getvalue()
def wait(c,jid):
    for i in range(200):
        d=c.get("/v1/jobs/"+jid,headers=H).json()
        if d["status"] in ("failed","succeeded"):return d
        time.sleep(.1)
    raise RuntimeError("timeout")
def run():
    with TestClient(api.app) as c:
        r=c.post("/v1/transcriptions",headers=H,data={"meeting_id":"speaker-test","title":"Synthetic review"},files=[("files",("a.wav",wav(10),"audio/wav")),("files",("b.wav",wav(10,hz=660),"audio/wav"))])
        assert r.status_code==202,r.text
        jid=r.json()["job_id"]; base=f"/v1/transcriptions/{jid}"
        assert wait(c,jid)["status"]=="succeeded"
        f=api.folder(jid); original=api.read_json(f/"meeting.json")
        assert speaker_review.source(f,api.read_json(f/"input.json")).name=="merged.flac"
        mock=original.copy();mock["speakers"]={"S1":"1","S2":"2","S3":"3"}
        mock["turns"]=[dict(id="T001",speaker_id="S1",start_ms=0,end_ms=10000,text="Synthetic one"),dict(id="T002",speaker_id="S2",start_ms=5000,end_ms=7000,text="Overlap"),dict(id="T003",speaker_id="S2",start_ms=10000,end_ms=16000,text="Synthetic two"),dict(id="T004",speaker_id="S3",start_ms=16000,end_ms=20000,text="Synthetic three")]
        api.write_json(f/"meeting.json",mock)
        assert c.get(base+"/speakers").status_code==401
        r=c.get(base+"/speakers",headers=H);assert r.status_code==200,r.text
        info=r.json();assert info["review"] is None and info["audio_available"]
        s1=next(s for s in info["speakers"] if s["id"]=="S1")
        assert s1["samples"][0]["end_ms"]<=5000
        url=s1["samples"][0]["url"]
        assert c.get(url).status_code==401
        response=c.get(url,headers=H)
        assert response.status_code==200 and response.headers["content-type"].startswith("audio/mpeg") and len(response.content)>100,response.status_code
        # Decode the returned MP3 and verify that the second recording's time offset
        # resolves to the second test tone rather than the first recording.
        second=next(s for s in info["speakers"] if s["id"]=="S2")["samples"][0]
        assert second["start_ms"]==10000 and second["duration_ms"]==6000
        mp3=c.get(second["url"],headers=H)
        assert mp3.status_code==200
        raw=subprocess.run(["ffmpeg","-nostdin","-v","error","-i","pipe:0","-f","s16le","-ac","1","-ar","16000","pipe:1"],input=mp3.content,capture_output=True,check=True).stdout
        pcm=struct.unpack("<"+"h"*(len(raw)//2),raw)
        assert abs(len(pcm)/16000-6)<.2
        middle=pcm[16000:32000]
        crossings=sum(a<0<=b for a,b in zip(middle,middle[1:]))
        assert 640<crossings<680,crossings
        assert c.get(base+"/speakers/S999/samples/0",headers=H).status_code==404
        assert c.post(base+"/minutes",headers=H,json={"speaker_review_required":True}).status_code==409
        old=c.post(base+"/minutes",headers=H,json={});assert old.status_code==202
        assert wait(c,old.json()["job_id"])["status"]=="succeeded"
        assert c.put(base+"/speakers/confirmation",headers=H,json={"names":{"S99":"unknown"}}).status_code==422
        assert c.put(base+"/speakers/confirmation",headers=H,json={"merge_into":{"S1":"S2","S2":"S1"}}).status_code==422
        assert c.put(base+"/speakers/confirmation",headers=H,json={"status":"skipped","names":{"S1":"bad"}}).status_code==422
        skip=c.put(base+"/speakers/confirmation",headers=H,json={"status":"skipped"});assert skip.status_code==200
        sk=c.post(base+"/minutes",headers=H,json={"speaker_review_required":True});assert sk.status_code==202
        assert wait(c,sk.json()["job_id"])["status"]=="succeeded"
        confirmed=c.put(base+"/speakers/confirmation",headers=H,json={"names":{"S1":"Sara","S2":"Amir"},"merge_into":{"S3":"S1"}})
        assert confirmed.status_code==200,confirmed.text
        m=c.post(base+"/minutes",headers=H,json={"speaker_review_required":True});assert m.status_code==202,m.text
        mid=m.json()["job_id"];assert wait(c,mid)["status"]=="succeeded"
        saved=api.read_json(api.folder(mid)/"input.json")["speaker_review"]
        assert saved["names"]=={"S1":"Sara","S2":"Amir"} and saved["merge_into"]=={"S3":"S1"}
        assert c.put(base+"/speakers/confirmation",headers=H,json={"names":{"S1":"Updated"}}).status_code==200
        assert api.read_json(api.folder(mid)/"input.json")["speaker_review"]==saved
        result=c.get("/v1/minutes/"+mid+"/result",headers=H);assert result.status_code==200 and result.json()["format"]=="markdown"
        d=api.read_json(f/"meeting.json");speaker_review.apply_review(d,saved)
        assert d["turns"][0]["speaker_name"]=="Sara" and d["turns"][3]["speaker_name"]=="Sara" and d["turns"][3]["id"]=="T004" and d["turns"][3]["speaker_id"]=="S3"
        assert d["turns"][3]["canonical_speaker_id"]=="S1"
        assert "speaker_name" not in api.read_json(f/"meeting.json")["turns"][0]
        # Intercept the outgoing real-provider request: no network or bill.
        from unittest.mock import patch
        captured={}
        def fake_response(req,*args,**kwargs):
            captured.update(json.loads(req.data))
            return {"choices":[{"message":{"content":"# Mock named output"},"finish_reason":"stop"}],"usage":{"cost":0},"id":"intercepted"}
        with patch.object(api,"MOCK",False),patch.object(api.providers,"response",fake_response):
            api.minutes(api.job(mid))
        supplied=json.loads(captured["messages"][1]["content"])
        assert supplied["turns"][0]["speaker_name"]=="Sara" and supplied["turns"][3]["speaker_name"]=="Sara"
        assert supplied["turns"][3]["id"]=="T004" and supplied["turns"][3]["speaker_id"]=="S3"
        assert captured["messages"][0]["content"].startswith(api.BASE)
        assert "Sara" not in captured["messages"][0]["content"]
        assert "\n\nUse confirmed speaker_name" in captured["messages"][0]["content"]
        assert api.read_json(api.folder(mid)/"minutes.json")["prompt_version"].endswith("+speaker-review-v1")
        # Audio source selection for old jobs and grouped-mode metadata.
        marker=f/"audio_source.json"; marker.unlink()
        assert speaker_review.source(f,api.read_json(f/"input.json")).name=="merged.flac"
        api.speaker_review.atomic_json(marker,{"path":"audio/000.wav"})
        assert speaker_review.source(f,api.read_json(f/"input.json")).name=="000.wav"
        api.speaker_review.atomic_json(marker,{"path":"missing.flac"})
        assert c.get(base+"/speakers",headers=H).json()["audio_available"] is False
        assert c.get(url,headers=H).status_code==410
        assert "Sara" not in (api.DATA/"events.jsonl").read_text(encoding="utf-8")
        print("PASS: speaker sample MP3 from merged audio, auth, invalid mapping, old flow, required review, skip, snapshot, merge, immutable source turn IDs and sanitized logs")
if __name__=="__main__":run()
