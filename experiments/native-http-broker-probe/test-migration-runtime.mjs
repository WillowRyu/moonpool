import assert from 'node:assert/strict';
import test from 'node:test';
import { setImmediate } from 'node:timers/promises';
import { runInNewContext } from 'node:vm';
import { migrationRuntimeScript } from './migration-runtime.mjs';

const routes = Object.fromEntries(
  ['login', 'profile', 'missing', 'moved', 'afterReset'].map((name) => [
    name,
    `https://fixture.invalid/${name}`,
  ]),
);
const location = 'https://fixture.invalid/destination';
const replies = {
  login: [
    'http.request',
    { url: routes.login, method: 'POST', body: '{}' },
    { ok: true, status: 200 },
  ],
  profile: [
    'http.request',
    { url: routes.profile, method: 'GET' },
    { ok: true, status: 200, bodyText: '{"step":"profile"}' },
  ],
  missing: ['http.request', { url: routes.missing, method: 'GET' }, { ok: true, status: 404 }],
  moved: [
    'http.request',
    { url: routes.moved, method: 'GET' },
    { ok: true, status: 302, headers: { location } },
  ],
  reset: ['http.resetSession', {}, { ok: true }],
  afterReset: [
    'http.request',
    { url: routes.afterReset, method: 'GET' },
    { ok: true, status: 401 },
  ],
};

function startClient() {
  const context = {};
  runInNewContext(migrationRuntimeScript(), context);
  const runtime = context.migrationProbe;
  assert.equal(runtime.start(JSON.stringify(routes)), 'ok');
  return runtime;
}

async function replyToPendingCall(runtime, [method, parameters, response]) {
  assert.deepEqual(JSON.parse(runtime.take()), { method, parameters });
  assert.equal(runtime.report(), 'null');
  assert.equal(runtime.reply(JSON.stringify(response)), 'ok');
  await setImmediate();
}

test('the fixture client waits for each broker reply and exposes a manual redirect', async () => {
  const runtime = startClient();
  for (const reply of Object.values(replies)) {
    await replyToPendingCall(runtime, reply);
  }
  assert.equal(runtime.take(), 'null');
  assert.deepEqual(JSON.parse(runtime.report()), {
    login: 200,
    profile: 200,
    profileStep: 'profile',
    missing: 404,
    redirect: 302,
    redirectLocation: location,
    reset: true,
    afterReset: 401,
  });
});

test('a broker failure ends the sequence without issuing another request', async () => {
  const runtime = startClient();
  assert.equal(runtime.reply(JSON.stringify({ ok: false, code: -32007 })), 'ok');
  await setImmediate();
  assert.equal(runtime.take(), 'null');
  assert.deepEqual(JSON.parse(runtime.report()), { error: 'migration failed' });
});

for (const [failedStep, reason] of [
  ['profile', 'network'],
  ['reset', 'sessionReset'],
]) {
  test(`the client stops after a failed ${failedStep} reply`, async () => {
    const runtime = startClient();
    for (const [label, reply] of Object.entries(replies)) {
      if (label === failedStep) {
        await replyToPendingCall(runtime, [
          reply[0],
          reply[1],
          { ok: false, code: -32007, reason },
        ]);
        break;
      }
      await replyToPendingCall(runtime, reply);
    }
    assert.equal(runtime.take(), 'null');
    assert.deepEqual(JSON.parse(runtime.report()), { error: 'migration failed' });
  });
}
