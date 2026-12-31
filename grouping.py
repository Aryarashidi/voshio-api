"""Versioned multipart recording manifest; no paths or timestamps accepted."""
import json

def parse_manifest(raw, count):
    try:
        data=json.loads(raw)
    except (TypeError, ValueError) as e:
        raise ValueError("recording_manifest must be valid JSON") from e
    if not isinstance(data,dict) or set(data)!={"devices"}:
        raise ValueError("recording_manifest requires only devices")
    devices=data["devices"]
    if not isinstance(devices,list) or not 1<=len(devices)<=3:
        raise ValueError("Provide one to three device groups")
    if not 1<=count<=30:
        raise ValueError("Provide one to thirty recording segments")
    ids=set();indices=[]
    for d in devices:
        if not isinstance(d,dict) or set(d)!={"device_id","file_indices"}:
            raise ValueError("Each device needs device_id and file_indices")
        key=d["device_id"]; xs=d["file_indices"]
        if not isinstance(key,str) or not key.strip() or key!=key.strip() or len(key)>128 or key in ids:
            raise ValueError("Unique nonempty device_id required")
        if not isinstance(xs,list) or not xs or any(type(i) is not int or not 0<=i<count for i in xs):
            raise ValueError("Invalid file_indices")
        ids.add(key);indices.extend(xs)
    if sorted(indices)!=list(range(count)):
        raise ValueError("Every uploaded file must be assigned exactly once")
    return devices
