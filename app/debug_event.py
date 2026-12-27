"""Opt-in diagnostic events. Never store raw URLs, payloads or cookie values."""
import json
import re
import time
from urllib.parse import urlencode

METHODS = {'GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS', 'HEAD'}
COUNTERS = {'count', 'total', 'page', 'pageSize', 'limit', 'offset', 'duration_ms',
            'error_code', 'code', 'size', 'quantity', 'remaining', 'retries', 'stock'}
FLAGS = {'ok', 'success', 'hasMore', 'cached', 'available', 'enabled', 'active'}
ENUMS = {
    'status': {'ok', 'pending', 'failed', 'ready', 'success', 'error', 'active', 'inactive'},
    'order': {'asc', 'desc'}, 'sort': {'date', 'name', 'price', 'count', 'stock'},
    'format': {'json', 'csv', 'xml'}, 'unit': {'ms', 's', 'bytes'},
}
CONTAINERS = {'data', 'items', 'result', 'results', 'meta', 'pagination', 'filters', 'stats', 'error'}
QUERY = {'page', 'pageSize', 'limit', 'offset', 'sort', 'order', 'format', 'active'}
COOKIE_FIELDS = ('cookies', 'setCookies', 'secure', 'httpOnly', 'sameSite')


def number(v):
    return type(v) is int and abs(v) <= 2147483647


def scalar(key, value):
    if key in COUNTERS | FLAGS and (number(value) or isinstance(value, bool)):
        return value
    if isinstance(value, str) and value in ENUMS.get(key, ()):
        return value
    return None


def filtered(value, depth=0):
    if depth > 5:
        return None
    if isinstance(value, list):
        return [v for item in value[:30] if (v := filtered(item, depth+1))]
    if not isinstance(value, dict):
        return None
    result = {}
    for key, item in value.items():
        if key in CONTAINERS:
            child = filtered(item, depth+1)
            if child:
                result[key] = child
        else:
            safe = scalar(key, item)
            if safe is not None:
                result[key] = safe
    return result


def headers(values):
    """Drop non-diagnostic fields, parameters and unrecognised header syntax."""
    result = []
    for key, value in values.items():
        key = key.lower()
        if not isinstance(value, str) or not value.isascii() or not value.isprintable():
            continue
        value = value.strip()
        if key in ('accept', 'content-type'):
            parts = [s.split(';', 1)[0].strip().lower() for s in value.split(',')]
            value = ', '.join(s for s in parts if re.fullmatch(
                r'(?:application|text|image|audio|video|multipart|\*)/(?:json|xml|html|plain|csv|form-data|octet-stream|x-www-form-urlencoded|png|jpeg|webp|gif|javascript|css|event-stream|problem\+json|\*)', s))
        elif key == 'content-length':
            if not re.fullmatch(r'[0-9]{1,12}', value):
                continue
        elif key == 'date':
            if not re.fullmatch(r'[A-Za-z]{3}, \d\d [A-Za-z]{3} \d{4} \d\d:\d\d:\d\d GMT', value):
                continue
        elif key in ('content-encoding', 'cache-control'):
            value = ', '.join(s for p in value.lower().split(',') if re.fullmatch(
                r'gzip|br|deflate|zstd|identity|no-store|no-cache|private|public|must-revalidate|max-age=\d{1,9}', s := p.strip()))
        else:
            continue
        if value:
            result.append(f'{key}: {value[:160]}')
    return '\n'.join(result)


def metadata(obj):
    info = {}
    if 'durationMs' in obj and number(obj['durationMs']) and obj['durationMs'] >= 0:
        info['durationMs'] = obj['durationMs']
    counts = obj.get('cookieStats', {})
    for field in COOKIE_FIELDS:
        n = counts.get(field)
        if number(n) and 0 <= n <= 10000:
            info[field] = n
    if 'requestBody' in obj:
        info['requestBody'] = filtered(obj['requestBody'])
    if 'route' not in obj:
        return info
    # Accept only static route templates, never an incoming request URL.
    path = obj['route']
    if len(path) > 256 or not re.fullmatch(r'(?:/(?:[a-z][a-z_-]{0,30}|v[0-9]{1,3}|\{[a-z_]{1,24}\})){1,12}/?|/', path):
        raise ValueError('Expected a route template')
    origin = obj.get('origin', '')
    if origin and not re.fullmatch(r'https?://[a-zA-Z0-9.-]{1,180}(?::[0-9]{1,5})?', origin):
        raise ValueError('Expected a fixed origin')
    query = {}
    for k, v in obj.get('query', {}).items():
        if k not in QUERY:
            continue
        if isinstance(v, str) and re.fullmatch(r'[0-9]{1,8}', v):
            v = int(v)
        if scalar(k, v) is not None:
            query[k] = v
    info.update(route=path, query=query,
                url=origin+path+('?' + urlencode(query) if query else ''))
    return info


def event(obj):
    name, method, code = obj['service'], obj['method'], obj['status']
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', name) or method not in METHODS:
        raise ValueError()
    if not number(code) or not 100 <= code <= 599:
        raise ValueError()
    info = metadata(obj)
    request = method+'\n'+headers(obj.get('requestHeaders', {}))
    response = str(code)+'\n'+headers(obj.get('responseHeaders', {}))
    if 'responseBody' in obj or 'body' in obj:
        safe = filtered(obj.get('responseBody', obj.get('body')))
        if safe is not None:
            response += '\n\n'+json.dumps(safe, indent=2)
    return [time.strftime('%H:%M:%S'), name, 'APP', request, response, info]
