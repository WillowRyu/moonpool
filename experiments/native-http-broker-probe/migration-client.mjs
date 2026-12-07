// Fixture client for the experimental broker results.
export function createMigrationClient(call) {
  async function request(method, url, body) {
    const parameters = { url, method };
    if (body !== undefined) {
      parameters.body = body;
    }
    const response = await call('http.request', parameters);
    if (response?.ok !== true || !Number.isInteger(response.status)) {
      throw new Error('Native request failed');
    }
    return {
      ok: response.status >= 200 && response.status < 300,
      status: response.status,
      body: response.bodyText,
      location: response.headers?.location ?? null,
    };
  }

  return {
    login: (url) => request('POST', url, '{}'),
    read: (url) => request('GET', url),
    async resetSession() {
      const response = await call('http.resetSession', {});
      if (response?.ok !== true) {
        throw new Error('Native session reset failed');
      }
    },
  };
}
