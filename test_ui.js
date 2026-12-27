const fs = require('fs')
const assert = require('assert')
const zlib = require('zlib')

const html = fs.readFileSync('app/index.html', 'utf8')
const script = html.split('<script>')[1].split('</script>')[0]
function declaration(name, isAsync = false) {
  const prefix = (isAsync ? 'async function ' : 'function ') + name + '('
  const start = script.indexOf(prefix)
  assert(start >= 0, `missing ${prefix}`)
  const endings = [script.indexOf('\nfunction ', start + prefix.length), script.indexOf('\nasync function ', start + prefix.length)].filter(index => index >= 0)
  const end = endings.length ? Math.min(...endings) : -1
  return script.slice(start, end < 0 ? undefined : end)
}
eval(declaration('headerValue'))
eval(declaration('requestKind'))
eval(declaration('httpMessage'))
eval(declaration('decodedBody', true))
eval(declaration('domainInput'))
const settingElements = {
  bypass: { value: 'example.com\n*.example.org, test.com，example.com' },
}
global.$ = id => settingElements[id]
assert.deepEqual(domainInput('bypass'), ['example.com', '*.example.org', 'test.com', 'example.com'])

function record(type = '', dest = '', url = 'https://api.example.com/v1/items') {
  return {
    port: '443', method: 'GET', code: '200',
    info: {
      url, httpVersion: '1.1', target: '/v1/items',
      requestHeaders: dest ? [['sec-fetch-dest', dest]] : [],
      responseHeaders: type ? [['content-type', type]] : [],
      responseBodyMeta: { contentType: type },
    },
    requestHeaders: dest ? [['sec-fetch-dest', dest]] : [],
    responseHeaders: type ? [['content-type', type]] : [],
  }
}

assert.equal(requestKind(record('application/json')), 'xhr')
assert.equal(requestKind(record('text/html', 'document')), 'html')
assert.equal(requestKind(record('text/html', 'empty')), 'xhr')
assert.equal(requestKind(record('image/png')), 'image')
assert.equal(requestKind(record('', '', 'https://cdn.example.com/a.webp')), 'image')
assert.equal(requestKind(record('text/javascript', 'script')), 'static')
assert.equal(requestKind(record('', '', 'https://cdn.example.com/app.woff2')), 'static')
assert.equal(requestKind(record('application/octet-stream')), 'other')
assert.equal(requestKind({ ...record(), port: 'APP' }), 'xhr')

const request = record('application/json')
request.method = 'POST'
request.info.target = '/v1/items?page=1'
request.requestHeaders = [
  ['host', 'api.example.com'], ['content-type', 'application/json'],
  ['content-length', '999'], ['transfer-encoding', 'chunked'],
]
request.info.requestHeaders = request.requestHeaders
const requestText = httpMessage(request, 'request', { text: '{"ok":true}', hasBody: true })
assert(requestText.startsWith('POST /v1/items?page=1 HTTP/1.1\r\nhost: api.example.com\r\n'))
assert(!requestText.includes('999'))
assert(!requestText.toLowerCase().includes('transfer-encoding'))
assert(requestText.includes('Content-Length: 11'))
assert(requestText.endsWith('\r\n\r\n{"ok":true}'))

const response = record('application/json')
response.info.reason = 'OK'
response.responseHeaders = [['content-type', 'application/json'], ['content-length', '1']]
response.info.responseHeaders = response.responseHeaders
const responseText = httpMessage(response, 'response', { text: '{"消息":"好"}', hasBody: true })
assert(responseText.startsWith('HTTP/1.1 200 OK\r\n'))
assert(responseText.includes(`Content-Length: ${new TextEncoder().encode('{"消息":"好"}').length}`))
const emptyResponse = httpMessage(response, 'response', { text: '', hasBody: false })
assert(emptyResponse.includes('content-length: 1'))

;(async () => {
  const original = new TextEncoder().encode('{"compressed":true}')
  const decoded = await decodedBody(zlib.gzipSync(original), 'gzip')
  assert.deepEqual(new Uint8Array(decoded), original)
  await assert.rejects(decodedBody(original, 'br'), /暂不支持/)
  console.log('request filters, standard HTTP messages and gzip copy OK')
})().catch(error => { console.error(error); process.exitCode = 1 })
