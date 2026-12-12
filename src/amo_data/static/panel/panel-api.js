/* Shared API transport for every Amo panel module. */
window.AmoApi = (function () {
  'use strict';
  var TOKEN_KEY = 'amo_panel_token';
  var DEFAULT_TIMEOUT_MS = 30000;
  function makeError(response, data, path) {
    var detail = data && typeof data === 'object' && data.detail != null ? data.detail
      : (data && typeof data === 'object' && data.msg != null ? data.msg : data);
    var message = typeof detail === 'string' ? detail
      : (detail == null || detail === '' ? ('HTTP ' + response.status) : JSON.stringify(detail));
    var error = new Error(message || ('HTTP ' + response.status));
    error.status = response.status; error.data = data; error.url = path;
    return error;
  }
  function assertSameOrigin(path) {
    var url = new URL(String(path), window.location.href);
    if (!/^https?:$/.test(url.protocol) || url.origin !== window.location.origin) {
      throw new Error('拒绝跨域 API 请求：' + url.origin);
    }
  }
  async function send(path, options) {
    options = options || {};
    assertSameOrigin(path);
    var method = String(options.method || 'GET').toUpperCase();
    var headers = Object.assign({}, options.headers || {});
    var body = options.body;
    var timeoutMs = Number(options.timeoutMs || DEFAULT_TIMEOUT_MS);
    var token = '';
    try { token = (localStorage.getItem(TOKEN_KEY) || '').trim(); } catch (e) {}
    if (token && !headers.Authorization) headers.Authorization = 'Bearer ' + token;
    if (body !== undefined && body !== null && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, timeoutMs);
    var started = performance.now();
    try {
      var response = await fetch(path, {
        method: method, headers: headers,
        body: body === undefined || body === null ? undefined : (typeof body === 'string' ? body : JSON.stringify(body)),
        cache: options.cache || 'no-store', credentials: 'same-origin', signal: controller.signal
      });
      var text = await response.text(), data = null;
      if (text) { try { data = JSON.parse(text); } catch (e) { data = text; } }
      var result = {response: response, data: data, elapsedMs: Math.round(performance.now() - started)};
      if (!response.ok && options.throwOnError !== false) throw makeError(response, data, path);
      return result;
    } catch (error) {
      if (error && error.name === 'AbortError') {
        var timeout = new Error('请求超时（' + Math.round(timeoutMs / 1000) + ' 秒）：' + path);
        timeout.name = 'TimeoutError'; timeout.url = path; throw timeout;
      }
      throw error;
    } finally { clearTimeout(timer); }
  }
  async function request(path, options) { return (await send(path, options)).data; }
  return Object.freeze({
    send: send, request: request,
    get: function (path, options) { return request(path, Object.assign({}, options || {}, {method: 'GET'})); },
    post: function (path, body, options) { return request(path, Object.assign({}, options || {}, {method: 'POST', body: body})); }
  });
})();
