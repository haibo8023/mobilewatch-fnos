from app.debug_event import event

row = event(dict(service="demo", method="GET", status=200,
                 requestHeaders={"Authorization":"hidden","Accept":"application/json"},
                 responseHeaders={"Set-Cookie":"hidden"},
                 body={"total":5,"ok":True,"secret":"hidden","page":"hidden"}))
assert 'hidden' not in repr(row)
assert 'application/json' in row[3] and '"total": 5' in row[4]
print('event filtering OK')
