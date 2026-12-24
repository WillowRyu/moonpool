// Its name is the URL that it asks for. No worker starts in a Portal.
fetch(self.name, { credentials: 'include' }).finally(() => postMessage('ran'));
