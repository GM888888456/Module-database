const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');

const source = fs.readFileSync(
  path.join(__dirname, '..', 'src', 'amo_data', 'static', 'panel', 'panel-01.js'),
  'utf8'
);
const start = source.indexOf('function buildBody(op, vals, rawEl){');
const end = source.indexOf('\nasync function runOp', start);
assert.notEqual(start, -1, 'buildBody must exist in the panel shell');
assert.ok(end > start, 'buildBody must end before runOp');

const context = {};
vm.createContext(context);
vm.runInContext(
  source.slice(start, end) + '\nthis.buildBody = buildBody;',
  context,
  { filename: 'panel-01.js#buildBody' }
);

test('valid advanced JSON is parsed as the request body', () => {
  const body = context.buildBody(
    { raw: true },
    {},
    { value: '{"owner_entity_id":"abc","limit":10}' }
  );
  assert.equal(JSON.stringify(body), '{"owner_entity_id":"abc","limit":10}');
});

test('malformed advanced JSON throws instead of creating a synthetic payload', () => {
  assert.throws(
    () => context.buildBody({ raw: true }, {}, { value: '{"broken":' }),
    /JSON 格式无效/
  );
});

test('request handler catches raw JSON errors before calling the API client', () => {
  const runStart = source.indexOf('async function runOp(');
  const runEnd = source.indexOf('\nconst PANEL_ICONS', runStart);
  assert.notEqual(runStart, -1);
  assert.ok(runEnd > runStart);
  const runSource = source.slice(runStart, runEnd);
  const validationCatch = runSource.indexOf("outEl.textContent = '请求未发送：'");
  const send = runSource.indexOf('window.AmoApi.send(');
  assert.ok(validationCatch >= 0, 'validation error must be shown in the output panel');
  assert.ok(send > validationCatch, 'validation must run before the API request');
  assert.match(runSource.slice(validationCatch, send), /return;/);
});
