const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(
  path.join(__dirname, '..', 'src', 'amo_data', 'static', 'panel', 'panel-api.js'),
  'utf8'
);

function loadApi(fetchImpl, token = 'test-token') {
  const window = {};
  const localStorage = { getItem: key => key === 'amo_panel_token' ? token : null };
  window.location = { href: 'https://panel.example/panel', origin: 'https://panel.example' };
  const context = {
    window,
    URL,
    localStorage,
    fetch: fetchImpl,
    performance,
    AbortController,
    setTimeout,
    clearTimeout
  };
  vm.createContext(context);
  vm.runInContext(source, context, { filename: 'panel-api.js' });
  return window.AmoApi;
}

test('request attaches bearer token and same-origin/no-store policy', async () => {
  let captured;
  const api = loadApi(async (url, options) => {
    captured = { url, options };
    return new Response('{"ok":true}', { status: 200 });
  });

  const data = await api.post('/v1/example', { value: 7 });
  assert.equal(data.ok, true);
  assert.equal(captured.url, '/v1/example');
  assert.equal(captured.options.method, 'POST');
  assert.equal(captured.options.headers.Authorization, 'Bearer test-token');
  assert.equal(captured.options.headers['Content-Type'], 'application/json');
  assert.equal(captured.options.credentials, 'same-origin');
  assert.equal(captured.options.cache, 'no-store');
  assert.equal(captured.options.body, '{"value":7}');
});

test('request exposes structured HTTP errors consistently', async () => {
  const api = loadApi(async () => new Response(
    '{"detail":"permission denied"}',
    { status: 403 }
  ));

  await assert.rejects(api.get('/private'), error => {
    assert.equal(error.status, 403);
    assert.equal(error.message, 'permission denied');
    assert.equal(error.url, '/private');
    return true;
  });
});

test('send can return non-2xx responses for diagnostic panels', async () => {
  const api = loadApi(async () => new Response(
    '{"detail":"unavailable"}',
    { status: 503 }
  ));

  const result = await api.send('/health/ready', {
    method: 'GET',
    throwOnError: false
  });
  assert.equal(result.response.status, 503);
  assert.equal(result.data.detail, 'unavailable');
  assert.equal(typeof result.elapsedMs, 'number');
});

test('request timeout aborts the underlying fetch', async () => {
  let aborted = false;
  const api = loadApi((_url, options) => new Promise((resolve, reject) => {
    options.signal.addEventListener('abort', () => {
      aborted = true;
      const error = new Error('aborted');
      error.name = 'AbortError';
      reject(error);
    });
  }));

  await assert.rejects(api.get('/slow', { timeoutMs: 5 }), error => {
    assert.equal(error.name, 'TimeoutError');
    assert.match(error.message, /请求超时/);
    return true;
  });
  assert.equal(aborted, true);
});


test('refuses cross-origin requests before sending a bearer token', async () => {
  let called = false;
  const api = loadApi(async () => {
    called = true;
    return new Response('{"ok":true}', { status: 200 });
  });

  await assert.rejects(
    api.get('https://attacker.example/collect'),
    /拒绝跨域 API 请求/
  );
  await assert.rejects(
    api.get('//attacker.example/collect'),
    /拒绝跨域 API 请求/
  );
  assert.equal(called, false);
});
