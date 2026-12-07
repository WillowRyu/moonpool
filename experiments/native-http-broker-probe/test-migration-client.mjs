import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { createMigrationClient } from './migration-client.mjs';

const service = 'https://fixture.invalid';
const login = 'c02-login-default-include';
const notFound = 'c06-status-404';
const redirect = 'c06-redirect-302';
const reset = 'c08-reset-leaves-host-alone';

async function capturedReport(platform) {
  const report = JSON.parse(
    await readFile(new URL(`./results/${platform}-c04.json`, import.meta.url), 'utf8'),
  );
  assert.equal(report.platform, platform);
  assert.equal(report.complete, true);
  return report;
}

async function replayMigration(report) {
  function outcome(caseId, label, operation) {
    const sample = report.observations.find((entry) => entry.case === caseId);
    return sample.steps.find((step) => step.label === label && step.op === operation).outcome;
  }

  const pending = [
    [
      'http.request',
      { url: `${service}/login`, method: 'POST', body: '{}' },
      outcome(login, 'login', 'request'),
    ],
    ['http.request', { url: `${service}/me`, method: 'GET' }, outcome(login, 'me', 'request')],
    [
      'http.request',
      { url: `${service}/missing`, method: 'GET' },
      outcome(notFound, 'failed', 'request'),
    ],
    [
      'http.request',
      { url: `${service}/moved`, method: 'GET' },
      outcome(redirect, 'moved', 'request'),
    ],
    ['http.resetSession', {}, outcome(reset, 'reset', 'reset')],
  ];
  const client = createMigrationClient(async (method, params) => {
    assert.notEqual(pending.length, 0, 'unexpected request or redirect follow-up');
    const [expectedMethod, expectedParams, response] = pending.shift();
    assert.deepEqual([method, params], [expectedMethod, expectedParams]);
    return response;
  });

  const signedIn = await client.login(`${service}/login`);
  assert.equal(signedIn.status, 200);
  assert.equal(signedIn.ok, true);
  const account = await client.read(`${service}/me`);
  assert.deepEqual(JSON.parse(account.body), { step: 'me', ok: true });
  const missing = await client.read(`${service}/missing`);
  assert.equal(missing.status, 404);
  assert.equal(missing.ok, false);
  const moved = await client.read(`${service}/moved`);
  assert.equal(moved.status, 302);
  assert.equal(moved.ok, false);
  assert.equal(new URL(moved.location).searchParams.get('step'), 'target');
  await client.resetSession();
  assert.deepEqual(pending, []);

  const arrivals = (caseId) =>
    report.requests.filter(({ case: name, event }) => name === caseId && event === 'arrived');
  const methodsByStep = (caseId) => arrivals(caseId).map(({ step, method }) => [step, method]);
  assert.deepEqual(methodsByStep(login), [
    ['login', 'POST'],
    ['me', 'GET'],
  ]);
  assert.deepEqual(arrivals(login).find(({ step }) => step === 'me').cookieFields, ['sid=login-a']);
  assert.deepEqual(methodsByStep(notFound), [['failed', 'GET']]);
  assert.deepEqual(methodsByStep(redirect), [
    ['moved', 'GET'],
    ['me', 'GET'],
  ]);
  assert.deepEqual(methodsByStep(reset), [
    ['login', 'GET'],
    ['hostCookie', 'GET'],
  ]);
}

for (const platform of ['android', 'ios']) {
  test(`${platform} recorded broker results work through the same fixture client`, async () => {
    await replayMigration(await capturedReport(platform));
  });
}

test('migration replay rejects a missing positive server receipt', async () => {
  const report = await capturedReport('android');
  for (const [caseId, label] of [
    [redirect, 'moved'],
    [login, 'login'],
    [notFound, 'failed'],
  ]) {
    const requests = report.requests.filter(
      (row) => row.case !== caseId || row.step !== label || row.event !== 'arrived',
    );
    assert.equal(requests.length, report.requests.length - 1);
    await assert.rejects(replayMigration({ ...report, requests }), { code: 'ERR_ASSERTION' });
  }
});

test('a native request failure stays distinct from an HTTP response', async () => {
  let calls = 0;
  const client = createMigrationClient(async () => {
    calls++;
    return { ok: false, code: -32007, error: 'fixture-owned detail' };
  });
  await assert.rejects(client.read(`${service}/me`), { message: 'Native request failed' });
  assert.equal(calls, 1);
});
