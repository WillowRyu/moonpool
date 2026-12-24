// An ordinary mini app: it greets its user, keeps a note and throws it away again.
async function start() {
  const client = await window.moonpool.connect();
  const { grantedScopes } = await client.initialize();
  const profile = await client.call('profile.get');
  const read = async () => (await client.call('storage.get', { key: 'note' })).value;

  const before = await read();
  await client.call('storage.set', { key: 'note', value: { text: 'Buy milk 🥛', done: false } });
  const kept = await read();
  await client.call('storage.delete', { key: 'note' });
  return { grantedScopes, profile, before, kept, after: await read() };
}

start().then(
  (value) => {
    window.t42page = { value };
  },
  (error) => {
    window.t42page = { error: `${error.name} ${error.code}` };
  },
);
