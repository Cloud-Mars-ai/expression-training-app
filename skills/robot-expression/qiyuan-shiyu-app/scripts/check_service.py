"""Optional administrator-side, read-only MCP check. Never part of the RPK."""
import http.client
import json
import os
import ssl
from urllib.parse import urlsplit


def post(url, headers, body, context=None):
    dest = urlsplit(url)
    if (dest.scheme != 'https' or not dest.hostname or dest.username is not None
            or dest.path != '/mcp' or dest.query or dest.fragment):
        raise ValueError('Expected HTTPS /mcp without credentials or parameters')
    conn = http.client.HTTPSConnection(dest.hostname, dest.port, timeout=10,
                                       context=context or ssl.create_default_context())
    try:
        conn.request('POST', dest.path, body=body.encode('utf-8'), headers=headers)
        resp = conn.getresponse()
        return {'ok': 200 <= resp.status < 300, 'status_code': resp.status,
                'body': resp.read(131072).decode('utf-8'), 'headers': dict(resp.getheaders())}
    finally:
        conn.close()


def probe(url, token, context=None):
    if not token:
        raise ValueError('Missing token')
    body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                       'params': {'name': 'next_review', 'arguments': {'user_id': 'shiyu-qa-001'}}})
    headers = {'content-type': 'application/json; charset=utf-8', 'accept': 'application/json, text/event-stream'}
    if post(url, headers, body, context)['status_code'] != 401:
        raise RuntimeError('Expected HTTP 401 without token')
    headers['authorization'] = 'Bearer ' + token
    response = post(url, headers, body, context)
    if not response['ok']:
        raise RuntimeError('Authenticated request failed: HTTP %d' % response['status_code'])
    result = json.loads(response['body'])['result']
    data = result.get('structuredContent') or json.loads(result['content'][0]['text'])
    if result.get('isError') or not isinstance(data['due_count'], int) or not data['recommendation']['reason_tts']:
        raise RuntimeError('Invalid next_review response')


if __name__ == '__main__':
    try:
        probe(os.environ.get('QIYUAN_MCP_URL', '').strip(), os.environ.get('QIYUAN_MCP_TOKEN', '').strip())
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        raise SystemExit('Check endpoint, TLS, secret and response format: ' + type(error).__name__) from None
    print('PASS HTTPS /mcp: anonymous 401, authorized next_review (shiyu-qa-001)')
