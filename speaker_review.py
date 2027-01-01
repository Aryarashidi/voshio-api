"""Speaker review data and bounded samples from the exact STT input audio."""
import json, os, re, subprocess, threading, uuid
from pathlib import Path

MAX_SAMPLE_MS = 8000
MAX_SAMPLES = 3
_SAMPLE_SLOTS = threading.BoundedSemaphore(2)

def atomic_json(path, data):
    temp=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)

def source(folder, request):
    # Historical jobs did not record audio source. Infer from original processing mode.
    marker=folder/"audio_source.json"
    if marker.exists():
        rel=json.loads(marker.read_text(encoding="utf-8"))["path"]
        audio=(folder/rel).resolve()
        if not audio.is_relative_to(folder.resolve()): return None
    else:
        groups=request.get("recording_devices") or []
        files=request["files"]
        if len(groups)>1: audio=folder/"grouped.flac"
        elif len(files)==1: audio=(folder/"merged.flac" if (folder/"merged.flac").is_file() else folder/"audio"/files[0]["stored"])
        else: audio=folder/"merged.flac"
    return audio if audio.is_file() else None

def candidates(data):
    """Keep references immutable; choose longest non-overlapping utterances first."""
    duration=int(float(data.get("duration_seconds") or 0)*1000)
    known=data.get("speakers") or {}
    intervals=[]
    for t in data.get("turns",[]):
        sid=t.get("speaker_id"); a=t.get("start_ms"); b=t.get("end_ms")
        if sid in known and type(a) is int and type(b) is int and 0<=a<b:
            b=min(b,duration) if duration else b
            if b>a: intervals.append((sid,a,b,t["id"]))
    intervals.sort(key=lambda t:t[1])
    result={}
    for sid in known:
        clips=[]
        for who,a,b,tid in intervals:
            if who!=sid: continue
            # Subtract intervals marked as another speaker, never intentionally sample overlap.
            pieces=[(a,b)]
            for other,x,y,_ in intervals:
                if x>=b:break
                if other==sid or y<=a:continue
                pieces=[piece for l,r in pieces for piece in ([(l,r)] if y<=l or x>=r else [(l,min(x,r)),(max(y,l),r)]) if piece[1]-piece[0]>=150]
                if not pieces: break
            for l,r in pieces:
                if r-l<150: continue
                n=min(r-l,MAX_SAMPLE_MS); start=l+(r-l-n)//2
                clips.append((r-l,start,start+n,tid))
        clips.sort(key=lambda c:(-c[0],c[1],c[3]))
        selected=[]
        for _,a,b,tid in clips:
            if any(tid==x["turn_id"] or not (b<=x["start_ms"] or a>=x["end_ms"]) for x in selected): continue
            selected.append(dict(turn_id=tid,start_ms=a,end_ms=b,duration_ms=b-a))
            if len(selected)==MAX_SAMPLES: break
        result[sid]=selected
    return result

def clip_file(folder, audio, sid, index, sample):
    if not re.fullmatch(r"S[1-9][0-9]*",sid):raise ValueError("Invalid speaker ID")
    directory=folder/"speaker_samples";directory.mkdir(exist_ok=True)
    output=directory/f"{sid}-{index}-{sample['start_ms']}-{sample['end_ms']}.mp3"
    if output.is_file() and output.stat().st_size>0:return output
    if not _SAMPLE_SLOTS.acquire(timeout=5):raise ValueError("Speaker sample service busy")
    temp=directory/(uuid.uuid4().hex+".tmp.mp3")
    try:
        if output.is_file() and output.stat().st_size>0:return output
        r=subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-protocol_whitelist","file,pipe","-y","-ss",f"{sample['start_ms']/1000:.3f}","-i",str(audio),"-t",f"{sample['duration_ms']/1000:.3f}","-map","0:a:0","-vn","-ac","1","-ar","16000","-c:a","libmp3lame","-b:a","48k",str(temp)],capture_output=True,timeout=60)
        if r.returncode or not temp.is_file() or temp.stat().st_size<=0:raise ValueError("Could not generate speaker sample")
        os.replace(temp,output)
        return output
    finally:
        try:temp.unlink(missing_ok=True)
        finally:_SAMPLE_SLOTS.release()

def validate(review, speakers):
    known=set(speakers)
    names=review["names"]; merges=review["merge_into"]
    if review["status"]=="skipped" and (names or merges):raise ValueError("Skipped review cannot include names or merges")
    if (set(names)|set(merges)|set(merges.values()))-known:raise ValueError("Unknown speaker ID")
    if any(k==v or v in merges for k,v in merges.items()):raise ValueError("Merge must point directly to an unmerged distinct speaker")
    for k,v in merges.items():
        if k in names:raise ValueError("Name the canonical merge target, not its aliases")
    return review

def apply_review(data, review):
    if not review or review["status"]!="confirmed":return
    names=review["names"]; merges=review["merge_into"]
    resolved={sid:names.get(merges.get(sid,sid)) for sid in data["speakers"]}
    data["speaker_review"]={"names":{sid:name for sid,name in resolved.items() if name},"merge_into":merges}
    for t in data["turns"]:
        sid=t.get("speaker_id");canonical=merges.get(sid,sid)
        if canonical!=sid:t["canonical_speaker_id"]=canonical
        if resolved.get(sid):t["speaker_name"]=resolved[sid]
