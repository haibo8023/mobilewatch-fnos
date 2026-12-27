from app.debug_event import event

row = event(dict(service="demo", method="GET", status=200,
                 requestHeaders={"Authorization":"hidden","Accept":"application/json"},
                 responseHeaders={"Set-Cookie":"hidden"},
                 body={"total":5,"ok":True,"secret":"hidden","page":"hidden"}))
assert 'hidden' not in repr(row)
assert 'application/json' in row[3] and '"total": 5' in row[4]
print('event filtering OK')
from pathlib import Path
import json

# Verify the actual example and rejection of unrelated fields at every layer.
sample = json.loads((Path(__file__).parent / 'examples/event.json').read_text())
sample['query'].update(access_token='hidden', sort='hidden', pageSize='12')
sample['requestHeaders'].update(Authorization='hidden', Cookie='hidden',
                                Accept='application/json; boundary=hidden')
sample['responseHeaders']['Set-Cookie'] = 'hidden'
sample['requestBody']['filters']['session'] = 'hidden'
sample['responseBody']['data'].update(token='hidden', items=[{'count': 0, 'user': 'hidden'}])
sample['cookieStats']['names'] = ['hidden']
sample['cookieStats']['secure'] = -1
row = event(sample)
info = row[5]
assert 'hidden' not in repr(row)
assert info['url'] == 'https://api.example.org/v1/items/{id}/availability?page=2&limit=10&order=asc&pageSize=12'
assert info['durationMs'] == 42 and 'secure' not in info and info['httpOnly'] == 1
assert info['requestBody']['filters']['available'] is True
assert json.loads(row[4].split('\n\n', 1)[1])['data']['items'] == [{'count': 0}]
for attr, invalid in [('origin','https://user:pass@example.org'),('route','/items/1234'),
                      ('route','/v1?token=hidden'),('method','TRACE'),('status',600)]:
    try:
        event({**sample, attr: invalid})
    except ValueError:
        pass
    else:
        raise AssertionError(attr)
print('nested fields, URL and metadata OK')
