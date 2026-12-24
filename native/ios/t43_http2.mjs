// The listener `second` of t43_services.py. It speaks HTTP/2 and passes each request on over
// HTTP/1.1 to the service, which answers it and writes it down. All requests of a connection
// use one connection there too. A field `x-reset` in an answer resets the stream instead.
// It ends with its input, and so with the script that started it.
//
// Usage: node t43_http2.mjs <folder with the certificates> <port of the service>
import { readFileSync } from 'node:fs';
import { createSecureServer } from 'node:http2';
import { Agent, request } from 'node:https';

const [folder, port] = process.argv.slice(2);
const file = (name) => readFileSync(`${folder}/${name}`);

const server = createSecureServer({ cert: file('server.pem'), key: file('server.key') });
server.on('session', (session) => {
  const agent = new Agent({ ca: file('ca.pem'), keepAlive: true, maxSockets: 1 });
  session.on('close', () => agent.destroy());
  session.on('stream', (stream, fields) => {
    const {
      ':method': method,
      ':path': path,
      ':authority': host,
      ':scheme': _,
      ...headers
    } = fields;
    const options = { agent, host: 'localhost', port, method, path, headers: { host, ...headers } };
    const passed = request(options, (answer) => {
      const { 'x-reset': code, connection, 'transfer-encoding': coding, ...given } = answer.headers;
      if (code !== undefined) {
        stream.close(Number(code));
        return;
      }
      stream.respond({ ':status': answer.statusCode, ...given }, { sendDate: false });
      answer.pipe(stream);
    });
    passed.on('error', () => stream.destroy());
    stream.on('error', () => passed.destroy());
    stream.pipe(passed);
  });
});
server.listen(0, '127.0.0.1', () => console.log(server.address().port));
process.stdin.resume().on('end', () => process.exit());
