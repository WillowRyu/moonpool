import { createMigrationClient } from './migration-client.mjs';

function createRuntime(createClient) {
  let pending = null;
  let result = null;
  let started = false;

  function call(method, parameters) {
    if (pending) {
      throw new Error('The fixture already has a pending request');
    }
    return new Promise((resolve) => {
      pending = { method, parameters, resolve };
    });
  }

  async function run(routes) {
    const client = createClient(call);
    const login = await client.login(routes.login);
    const profile = await client.read(routes.profile);
    const missing = await client.read(routes.missing);
    const redirect = await client.read(routes.moved);
    await client.resetSession();
    const afterReset = await client.read(routes.afterReset);
    return {
      login: login.status,
      profile: profile.status,
      profileStep: JSON.parse(profile.body).step,
      missing: missing.status,
      redirect: redirect.status,
      redirectLocation: redirect.location,
      reset: true,
      afterReset: afterReset.status,
    };
  }

  return {
    start(routes) {
      if (started) {
        throw new Error('The fixture has already started');
      }
      started = true;
      run(JSON.parse(routes)).then(
        (value) => {
          result = value;
        },
        () => {
          result = { error: 'migration failed' };
        },
      );
      return 'ok';
    },
    take() {
      return JSON.stringify(pending && { method: pending.method, parameters: pending.parameters });
    },
    reply(response) {
      if (!pending) {
        throw new Error('The fixture has no pending request');
      }
      const data = JSON.parse(response);
      const { resolve } = pending;
      pending = null;
      resolve(data);
      return 'ok';
    },
    report() {
      return JSON.stringify(result);
    },
  };
}

export function migrationRuntimeScript() {
  return `globalThis.migrationProbe = (${createRuntime.toString()})(${createMigrationClient.toString()}); 'ok';`;
}
