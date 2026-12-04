import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

test('a delayed cookie becomes visible when the control receives the HTTPS response', async () => {
  const script = readFileSync(new URL('./retirement-locality.js', import.meta.url), 'utf8');
  const window = {};
  let visible = '';
  let pending;
  const document = {
    get cookie() {
      return visible;
    },
    set cookie(value) {
      [pending] = value.split(';');
    },
  };
  let answer;
  const response = new Promise((resolve) => {
    answer = resolve;
  });
  let requests = 0;
  runInNewContext(script, {
    URL,
    URLSearchParams,
    window,
    document,
    location: { href: 'https://localhost:8443/c10/example/page?role=H' },
    crypto: { randomUUID: () => 'first-document' },
    fetch() {
      requests++;
      return response;
    },
  });

  assert.equal(window.c10Control.observe('before'), null);
  assert.equal(window.c10Control.observe('before'), null);
  assert.equal(requests, 1);
  visible = pending;
  answer({ status: 204 });
  await new Promise((resolve) => setImmediate(resolve));

  const sample = window.c10Control.observe('before');
  assert.equal(sample.afterCookies, 'mp_c10_before=fixture-H');
  assert.equal(sample.immediateCookies, '');
});
