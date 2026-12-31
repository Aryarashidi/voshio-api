"""Private HTTP client; never sends API/provider credentials to the audio worker."""
from contextlib import ExitStack
import hashlib,json,os,time
from pathlib import Path
import httpx
import providers

URL=os.environ.get("AUDIO_PIPELINE_URL","").rstrip("/")
KEY=os.environ.get("AUDIO_INTERNAL_KEY","")
TIMEOUT=int(os.environ.get("AUDIO_PIPELINE_TIMEOUT_SECONDS","11000"))
def enabled():return bool(URL and len(KEY)>=16)
def process(jid, folder, files, groups, progress):
    if not enabled():raise providers.Issue("Grouped recording service is not configured.")
    route="/internal/v1/audio-jobs/"+jid
    target=folder/"grouped.flac";temp=folder/"grouped.tmp"
    deadline=time.monotonic()+TIMEOUT
    try:
        with httpx.Client(base_url=URL,headers={"X-Audio-Key":KEY},timeout=httpx.Timeout(120,connect=10),trust_env=False) as c:
            r=c.get(route)
            if r.status_code==404:
                with ExitStack() as stack:
                    parts=[("files",(p.name,stack.enter_context(p.open("rb")),"application/octet-stream")) for p in files]
                    r=c.put(route,data={"recording_manifest":json.dumps({"devices":groups},ensure_ascii=False)},files=parts)
                if r.status_code==409:r=c.get(route)
                r.raise_for_status()
            else:
                r.raise_for_status()
                if r.json()["status"]=="failed":
                    r=c.post(route+"/retry");r.raise_for_status()
            info=r.json();last_progress=None
            while True:
                if info["status"]=="succeeded":break
                if info["status"]=="failed":raise providers.Issue("Audio alignment or fusion failed; no transcription was requested.")
                if info["status"] not in ("queued","running"):raise ValueError("unknown status")
                value={"queued":6,"starting":7,"alignment":10,"quality":17,"reference":20,"fusion":24}.get(info.get("stage"),7)
                if value!=last_progress:progress(value);last_progress=value
                if time.monotonic()>deadline:raise providers.Issue("Audio processing timed out; check worker status before retry.")
                time.sleep(1)
                r=c.get(route);r.raise_for_status();info=r.json()
            expected=info["output_sha256"];size=info["output_bytes"]
            if not isinstance(size,int) or not 0<size<providers.MAX_BYTES:raise ValueError("invalid size")
            digest=hashlib.sha256();received=0
            with c.stream("GET",route+"/result") as r:
                r.raise_for_status()
                if r.headers.get("X-Audio-SHA256")!=expected:raise ValueError("invalid checksum header")
                with temp.open("wb") as w:
                    for block in r.iter_bytes():
                        received+=len(block)
                        if received>size:raise ValueError("excess output")
                        w.write(block);digest.update(block)
            if received!=size or digest.hexdigest()!=expected:raise ValueError("invalid output")
            coverage=c.get(route+"/coverage");coverage.raise_for_status()
            data=coverage.json();end=0
            for s in data["coverage"]:
                if s["start_sample"]!=end or s["end_sample"]<=end or not s["devices"]:raise ValueError("invalid coverage")
                end=s["end_sample"]
            if end!=data["samples"] or end<=0:raise ValueError("invalid coverage")
            providers.save(folder/"coverage.json",json.dumps(data,ensure_ascii=False))
            os.replace(temp,target)
            return target
    except (httpx.HTTPError,ValueError,KeyError,TypeError,OSError) as e:
        raise providers.Issue("Audio pipeline unavailable or returned invalid output; no transcription was requested.") from e
    finally:temp.unlink(missing_ok=True)
