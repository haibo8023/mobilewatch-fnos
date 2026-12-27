import asyncio as a,h11,ipaddress,socket,time
def cookie_stats(headers,response):
 if not response:
  return {'cookies':sum(1 for k,v in headers if k==b'cookie'
                        for item in v.split(b';') if b'=' in item)}
 result={'setCookies':0,'secure':0,'httpOnly':0,'sameSite':0}
 for k,v in headers:
  if k!=b'set-cookie':continue
  result['setCookies']+=1
  flags={part.split(b'=',1)[0].strip().lower() for part in v.split(b';')[1:]}
  for key in ('secure','httpOnly','sameSite'):
   if key.lower().encode() in flags:result[key]+=1
 return result

def summary(buf,response,info):
 try:
  c=h11.Connection(h11.CLIENT if response else h11.SERVER)
  c.receive_data(buf)
  e=c.next_event()
  if not isinstance(e,(h11.Request,h11.Response,h11.InformationalResponse)):return ''
  title=str(e.status_code) if response else e.method.decode('ascii')
  fields=[k.decode()+': '+v[:150].decode('latin1') for k,v in e.headers if k in (b'accept',b'accept-encoding',b'content-type',b'content-length',b'content-encoding',b'cache-control',b'date')]
  info.update(cookie_stats(e.headers,response))
  return '\n'.join([title]+fields)
 except Exception:return ''
async def client(r,w):
 other=None
 try:
  async with a.timeout(12):
   read=r.readexactly
   ver,n=await read(2)
   if ver!=5 or 0 not in await read(n):return
   w.write(b'\x05\x00')
   if await read(3)!=b'\x05\x01\x00':return
   kind=(await read(1))[0]
   if kind==3:host=(await read((await read(1))[0])).decode('ascii')
   elif kind in (1,4):host=str(ipaddress.ip_address(await read(4 if kind==1 else 16)))
   else:return
   if await read(2)!=b'\x00P':return
   row=[time.strftime('%H:%M:%S'),host,'80','','',{'transport':'TCP'}]
   rows.appendleft(row)
   ips=await a.get_running_loop().getaddrinfo(host,80,type=socket.SOCK_STREAM)
   ip=next(x[4][0] for x in ips if ipaddress.ip_address(x[4][0]).is_global and not ipaddress.ip_address(x[4][0]).is_multicast)
   remote,other=await a.open_connection(ip,80)
   w.write(b'\x05\x00\x00\x01'+bytes(6))
  start=time.monotonic()
  async def pump(src,dst,idx):
   buf=b''
   while chunk:=await a.wait_for(src.read(32768),180):
    dst.write(chunk)
    if buf is not None:
     buf+=chunk[:16384-len(buf)]
     if b'\r\n\r\n' in buf or len(buf)>=16384:
      value=summary(buf.split(b'\r\n\r\n')[0]+b'\r\n\r\n',idx==4,row[5])
      if value:row[idx]=value+('\n%d ms'%((time.monotonic()-start)*1000) if idx==4 else '')
      buf=None
    await dst.drain()
   dst.write_eof()
  async with a.TaskGroup() as group:
   group.create_task(pump(r,other,3))
   group.create_task(pump(remote,w,4))
 except Exception:
  if other is None:w.write(b'\x05\x01\x00\x01'+bytes(6))
 finally:
  if other:other.close()
  w.close()
async def serve(queue):
 global rows
 rows=queue
 server=await a.start_server(client,'127.0.0.1',29884)
 await server.serve_forever()
