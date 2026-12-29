"""Voshio Azure Speech test client (no API keys on disk)."""
import json, os, time, sys, threading, queue, math, re, uuid, wave, shutil, subprocess, hashlib, http.client, socket, ssl
from pathlib import Path
from datetime import datetime
from urllib import request, error, parse
ROOT=Path(__file__).resolve().parent
PROMPT=ROOT/'minutes-instructions.md'
STT='MAI-Transcribe-2.5'
SOL='openai/gpt-6.2-sol'
API_VERSION='2025-10-15'
MAX_BYTES=249_000_000
MAX_SECONDS=7200
MIME={'.wav':'audio/wav','.mp3':'audio/mpeg','.flac':'audio/flac','.ogg':'audio/ogg','.opus':'audio/ogg'}
INPUT=set(MIME)|{'.m4a','.mp4','.webm','.aac','.wma'}
class Issue(Exception): pass
def instruction():
    try: s=PROMPT.read_text(encoding='utf-8-sig')
    except (OSError,UnicodeError): raise Issue('minutes-instructions.md missing or unreadable. Restore it as UTF-8.')
    if not s.strip(): raise Issue('minutes-instructions.md is empty. Edit and save it.')
    return s
def dump(obj): return json.dumps(obj,ensure_ascii=False,indent=2)
def save(path,data):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(data,encoding='utf-8')
    tmp.replace(path)

def stamp(ms):
    if ms is None:return '?'
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02}.{ms%1000:03}'

def line(x):
    return f"{x['id']} [{stamp(x['start_ms'])} - {stamp(x['end_ms'])}] {x['speaker_id'] or '?'}"
def render(s,data):
    if not s.strip():raise Issue('Empty Sol response.')
    if not s.lstrip().startswith('{'):return s
    obj=json.loads(s)
    if 'items' not in obj:return s
    refs={x['id']:line(x) for x in data['turns']}
    out=['# صورت‌جلسه']
    if not isinstance(obj['items'],list):raise Issue('Invalid items.')
    if not obj['items']:out.append('موردی استخراج نشد.')
    for item in obj['items']:
        if not item.get('evidence') or (item.get('owner') and item['owner'] not in data['speakers']):
            raise Issue('Invalid evidence or speaker ID.')
        out.append('## '+{'decision':'تصمیم','conditional':'تصمیم مشروط','action':'اقدام','question':'پرسش باز'}[item['type']])
        out.append(item['text'])
        for k,l in [('owner','مسئول'),('due','موعد'),('condition','شرط')]:
            if item.get(k):out.append('- '+l+' — '+item[k])
        out.append('شواهد\n\n'+'\n'.join('- '+refs[x] for x in item['evidence']))
    return '\n\n'.join(out)

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args): return None
def endpoint(value):
    value=value.strip()
    if not value.startswith('https://'): value='https://'+value
    try:
        u=parse.urlsplit(value); port=u.port
    except ValueError:raise Issue('Invalid Azure endpoint.') from None
    if not (u.scheme=='https' and u.netloc==u.hostname and port is None and
            not u.query and not u.fragment and u.path in ('','/') and
            re.fullmatch(r'[a-z0-9-]+\.(cognitiveservices\.azure\.com|api\.cognitive\.microsoft\.com)',u.hostname or '')):
        raise Issue('Endpoint must be the HTTPS Speech endpoint from Azure (no path or key).')
    return 'https://'+u.hostname+'/speechtotext/transcriptions:transcribe?api-version='+API_VERSION
def secret(key,name):
    key=key.strip()
    if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        raise Issue('Enter a valid '+name+' API key.')
    return key
def definition(diarize=True):
    return {'enhancedMode':{'enabled':True,'model':STT},
            'diarization':{'enabled':bool(diarize)},
            'modelOptions':{'timestamps':'segment','transcribeStyle':'verbatim'}}
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
def ffmpeg():
    candidates=[ROOT/'ffmpeg.exe',*ROOT.glob('vendor/imageio_ffmpeg/binaries/ffmpeg*')]
    for p in candidates:
        if p.is_file():return str(p)
    return shutil.which('ffmpeg.exe') or shutil.which('ffmpeg')
def audio_duration(p):
    if p.suffix.lower()=='.wav':
        try:
            with wave.open(str(p)) as w: return w.getnframes()/w.getframerate()
        except (wave.Error,EOFError): pass
    exe=ffmpeg()
    if exe:
        r=subprocess.run([exe,'-nostdin','-protocol_whitelist','file,pipe','-i',str(p)],
                         capture_output=True,text=True,errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        m=re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',r.stderr)
        if m: return int(m[1])*3600+int(m[2])*60+float(m[3])
    return None
def prepare(p,folder,notify):
    if not p.is_file() or p.stat().st_size<=0 or p.suffix.lower() not in INPUT:
        raise Issue('Choose a nonempty audio file (WAV, MP3, FLAC, OGG, M4A, MP4, WebM).')
    dur=audio_duration(p)
    if dur is not None and dur>=MAX_SECONDS:raise Issue('Fast transcription 2025-10-15 requires audio shorter than 2 hours. No automatic splitting.')
    # Keep supported audio untouched, even when long. Convert only if not natively supported or too large.
    if p.suffix.lower() in MIME and p.stat().st_size<MAX_BYTES:
        return p,dur
    exe=ffmpeg()
    if not exe:raise Issue('Install FFmpeg with Setup-FFmpeg.cmd to convert this format or large file.')
    out=folder/'converted.flac'
    notify('Converting locally to FLAC (no splitting).',None)
    cmd=[exe,'-nostdin','-v','error','-xerror','-protocol_whitelist','file,pipe','-i',str(p),'-map','0:a:0','-vn','-ar','16000','-ac','1','-c:a','flac',str(out)]
    r=subprocess.run(cmd,capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if r.returncode or not out.is_file() or not 0<out.stat().st_size<MAX_BYTES:
        raise Issue('Converted audio is invalid or above 249 MB. No automatic splitting.')
    dur=audio_duration(out) or dur
    if dur is not None and dur>=MAX_SECONDS:raise Issue('Audio must be shorter than 2 hours.')
    return out,dur
def multipart(audio,options,boundary,progress):
    opening=(f'--{boundary}\r\nContent-Disposition: form-data; name="definition"\r\n\r\n'
             +json.dumps(options,ensure_ascii=False)+f'\r\n--{boundary}\r\n'
             f'Content-Disposition: form-data; name="audio"; filename="audio{audio.suffix.lower()}"\r\n'
             f'Content-Type: {MIME[audio.suffix.lower()]}\r\n\r\n').encode('utf-8')
    closing=f'\r\n--{boundary}--\r\n'.encode()
    total=len(opening)+audio.stat().st_size+len(closing)
    def body():
        n=0;progress(0,total)
        yield opening;n+=len(opening);progress(n,total)
        with audio.open('rb') as f:
            for block in iter(lambda:f.read(65536),b''):
                yield block;n+=len(block);progress(n,total)
        yield closing;n+=len(closing);progress(n,total)
    return total,body()
def redact(value,keys):
    value=str(value)
    for k in keys:
        if k:value=value.replace(k,'[REDACTED]')
    value=re.sub(r'(?i)(https?://)[^/\s@]+@',r'\1[REDACTED]@',value)
    return value[:4096]
def transport_error(e,keys):
    reason=getattr(e,'reason',e)
    error_type=type(reason).__name__
    if isinstance(reason,socket.gaierror):kind='DNS resolution failed'
    elif isinstance(reason,ssl.SSLError):kind='TLS or certificate error'
    elif isinstance(reason,TimeoutError):kind='Socket timeout'
    elif isinstance(reason,http.client.RemoteDisconnected):kind='Remote side closed the connection without HTTP response'
    elif isinstance(reason,http.client.IncompleteRead):kind='HTTP response was truncated'
    elif isinstance(reason,ConnectionResetError):kind='Connection reset by remote side or network'
    elif isinstance(reason,ConnectionRefusedError):kind='Connection refused'
    elif isinstance(reason,BrokenPipeError):kind='Connection broke during sending'
    else:kind='Transport error'
    return f'{kind} ({type(e).__name__}/{error_type}): {redact(reason,keys)}'
def response_headers(h):
    if not h:return {}
    return {k:h.get(k) for k in ('x-ms-request-id','apim-request-id','request-id','x-ms-correlation-request-id','x-request-id','Retry-After','Date') if h.get(k)}
def response(req,timeout,provider,keys,diagnostics=None):
    try:
        with request.build_opener(NoRedirect).open(req,timeout=timeout) as r:
            if diagnostics is not None: diagnostics.update(http_status=r.status,headers=response_headers(r.headers))
            raw=r.read()
            if any(k and k.encode() in raw for k in keys):raise Issue('Response contained a key; not saved.')
            try:return json.loads(raw)
            except (ValueError,TypeError):
                raise Issue(f'{provider}: HTTP {r.status} but invalid JSON response. {redact(response_headers(r.headers),keys)}') from None
    except error.HTTPError as e:
        if diagnostics is not None: diagnostics.update(http_status=e.code,headers=response_headers(e.headers))
        try:raw=e.read(4096).decode('utf-8','replace')
        except (OSError,http.client.HTTPException) as read_error:raw='Could not read error response: '+transport_error(read_error,keys)
        raw=redact(raw,keys)
        hint={401:'Check the key and resource endpoint.',403:'Check permissions, tier and resource network settings.',
              408:'Provider timed out; check usage before retry.',429:'Quota or capacity limit; check usage before retry.',
              413:'Audio exceeds API size limit.',400:'Check model, format, duration and request parameters.'}.get(e.code,'Check the service status and billing before retry.')
        raise Issue(f'{provider} HTTP {e.code}: {hint}\n{raw}\nRequest IDs: {redact(response_headers(e.headers),keys)}') from None
    except (error.URLError,TimeoutError,OSError,http.client.HTTPException) as e:
        raise Issue(f'{provider}: {transport_error(e,keys)}. No confirmed result; check billing before retry.') from None
def azure_post(url,key,audio,options,progress,diagnostics=None):
    boundary='voshio'+uuid.uuid4().hex
    n,body=multipart(audio,options,boundary,progress)
    req=request.Request(url,data=body,method='POST',headers={
        'Ocp-Apim-Subscription-Key':key,'Content-Type':'multipart/form-data; boundary='+boundary,'Content-Length':str(n)})
    return response(req,900,'Azure',[key],diagnostics)
def sol_post(key,data):
    body=dump({'model':SOL,'provider':{'data_collection':'deny'},'messages':[
         {'role':'system','content':instruction()},{'role':'user','content':dump(data)}]}).encode('utf-8')
    req=request.Request('https://openrouter.ai/api/v1/chat/completions',data=body,method='POST',
                        headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    return response(req,900,'OpenRouter',[key])
def meeting(r):
    if not isinstance(r,dict) or r.get('error'):raise Issue('Azure returned an error or invalid transcription.')
    if not isinstance(r.get('phrases'),list) and not isinstance(r.get('combinedPhrases'),list):
        raise Issue('Unexpected Azure response: no phrases or combinedPhrases.')
    full='\n'.join(str(x.get('text') or '').strip() for x in r.get('combinedPhrases',[]) if isinstance(x,dict)).strip()
    turns=[];ids={}
    for x in r.get('phrases') or []:
        t=str(x.get('text') or '').strip()
        if not t:continue
        label=x.get('speaker')
        sid=ids.setdefault(str(label),'S'+str(len(ids)+1)) if label is not None else None
        a=x.get('offsetMilliseconds');d=x.get('durationMilliseconds')
        a=a if type(a)==int and a>=0 else None
        b=a+d if a is not None and type(d)==int and d>=0 else None
        turns.append(dict(id=f'T{len(turns)+1:03}',speaker_id=sid,start_ms=a,end_ms=b,text=t))
    if not turns and full:turns=[dict(id='T001',speaker_id=None,start_ms=None,end_ms=None,text=full)]
    if not turns:raise Issue('No recognized speech. Raw response saved.')
    if not full:full='\n'.join(x['text'] for x in turns)
    data=dict(id='M01',date=None,timezone=None,speakers={v:k for k,v in ids.items()},turns=turns)
    if ''.join(full.split())!=''.join(''.join(x['text'].split()) for x in turns):data['raw_transcript']=full
    return data,full
