"""Small, explicit schema for instrumentation in a user's own services."""
import re
import time

def headers(values):
    allowed = {'accept', 'content-type', 'content-length', 'content-encoding', 'date', 'cache-control'}
    return '\n'.join(f'{k.lower()}: {v[:160]}' for k, v in values.items()
                     if k.lower() in allowed and isinstance(v, str) and v.isprintable())

def event(obj):
    name = obj['service']
    method = obj['method']
    code = obj['status']
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', name) or method not in ('GET','POST','PUT','PATCH','DELETE','OPTIONS','HEAD'):
        raise ValueError()
    if type(code) is not int or not 100 <= code <= 599:
        raise ValueError()
    body = obj.get('body', {})
    # Only diagnostic counters and flags are accepted. No arbitrary payloads.
    safe = {k: v for k, v in body.items() if k in ('ok','count','total','page','duration_ms','error_code')
            and type(v) in (int,bool) and abs(v) <= 2147483647}
    import json
    return [time.strftime('%H:%M:%S'),name,'APP',method+'\n'+headers(obj.get('requestHeaders', {})),
            str(code)+'\n'+headers(obj.get('responseHeaders', {}))+'\n\n'+json.dumps(safe,indent=2)]
