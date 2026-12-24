"""Plants each defect into its own copy of the service code, compiles all copies at once and runs the cases on each.
Usage: defects.py [numbers…]"""
import sys, json, shutil, subprocess, time, concurrent.futures as cf
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import desk
import verify_t40
V = desk.V
X, S, N, C = 'ServiceExchange.kt', 'NativeSession.kt', 'NativeServices.kt', 'CredentialFreeClient.kt'
M = [
 (X, 'body != null || method in setOf("POST", "PUT", "PATCH")', 'body != null'),
 (X, 'method in setOf("POST", "PUT", "PATCH")', 'method in setOf("POST", "PUT", "PATCH", "DELETE")'),
 (X, 'status !in 200..599', 'status !in 100..599'),
 (X, 'status !in 200..599', 'status !in 200..999'),
 (X, 'status !in 200..599', 'status !in 200..499'),
 (X, 'if (name == "location" && values.size > 1) throw IOException("the location is ambiguous")\n', ''),
 (X, '|| values.size > 1 && name !in LISTS', ''),
 (X, 'values.joinToString(", ")', 'values.joinToString(",")'),
 (X, 'if (value.any { it in "\\r\\n\\u0000" }) throw IOException("a header is malformed")\n', ''),
 *[(X, f'"{name}", ', '') for name in ['cache-control', 'content-type', 'date', 'location', 'retry-after', 'server']],
 (X, '"server", "www-authenticate")', '"server")'),
 (X, 'setOf("cache-control", "www-authenticate")', 'setOf("cache-control")'),
 (X, 'status == 204 || status == 304', 'status == 204'),
 (X, 'status == 204 || status == 304', 'status == 304'),
 (X, 'if (source.exhausted()) return ""\n', ''),
 (X, '.map { it.trim().lowercase() }', '.map { it.trim() }'),
 (X, 'setOf("", "identity")', 'setOf("")'),
 (X, 'listOf("gzip") -> Limited(GzipSource(source)).buffer()', 'listOf("gzip") -> source'),
 (X, 'else -> throw IOException("the content coding is unknown")', 'else -> source'),
 (X, 'left < 0', 'left <= 0'),
 (X, 'left < 0', 'left < -1'),
 (X, 'Limited(response.body.source()).buffer()', 'response.body.source()'),
 (X, 'Limited(GzipSource(source)).buffer()', 'GzipSource(source).buffer()'),
 (X, 'Charsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(content.readByteArray())).toString()', 'content.readUtf8()'),
 (X, 'response.newBuilder().code(200).headers(Headers.headersOf()).build()', 'response'),
 (X, '.code(200)', ''),
 (X, '.headers(Headers.headersOf())', ''),
 (X, 'if ("range" in headers) complete.removeHeader("Accept-Encoding")\n', ''),
 (X, 'complete.header(name, value)', 'complete.addHeader(name, value)'),
 (X, 'if (cookies.isNotEmpty()) complete', 'complete'),
 (X, 'complete.header("Cookie", cookies)', 'complete.addHeader("cookie", cookies)'),
 (X, '.readTimeout(STALL_SECONDS, TimeUnit.SECONDS)\n', ''),
 (X, '.addNetworkInterceptor(Unseen)', '.addInterceptor(Unseen)'),
 (S, 'sessions.getOrPut(appId) { NativeSession(publicSuffixes, clock, clear) }', 'NativeSession(publicSuffixes, clock, clear)'),
 (S, 'sessions.getOrPut(appId)', 'sessions.getOrPut("")'),
 (S, 'ServiceExchange.CLIENT.newBuilder().connectionPool(newConnectionPool()).build()', 'ServiceExchange.CLIENT'),
 (S, 'if (generation == null) Outcome.SESSION_RESET else step(jar, clock())', 'step(jar, clock())'),
 (S, 'generation ?: return Outcome.SESSION_RESET', 'generation ?: Generation()'),
 (S, 'generation = null\n        ended', 'ended'),
 (S, 'ended.unanswered.forEach { it.complete(Outcome.SESSION_RESET) }\n', ''),
 (S, 'ended.unanswered.forEach { it.complete(Outcome.SESSION_RESET) }', 'ended.unanswered.forEach { it.complete(Outcome.NETWORK) }'),
 (S, 'clear(jar)\n', ''),
 (S, 'clear(jar)\n        } catch (_: Exception) {\n            return Outcome.SESSION_RESET\n        }', 'clear(jar)\n        } catch (_: Exception) {\n        }'),
 (S, 'clear(jar)\n        } catch (_: Exception) {\n            return Outcome.SESSION_RESET\n        }', 'clear(jar)\n        } catch (_: Exception) {\n            return Outcome.DONE\n        }'),
 (S, 'generation = Generation()\n', 'generation = ended\n'),
 (S, 'generation?.also { it.unanswered += answer }', '(generation ?: Generation()).also { it.unanswered += answer }'),
 (S, 'begun.unanswered -= answer\n', ''),
 (S, 'ThreadPoolExecutor(6, 6,', 'ThreadPoolExecutor(7, 7,'),
 (S, 'ThreadPoolExecutor(6, 6,', 'ThreadPoolExecutor(5, 5,'),
 (S, 'LinkedBlockingQueue()', 'java.util.concurrent.LinkedBlockingDeque<Runnable>().let { queue -> object : java.util.concurrent.AbstractQueueStub(queue) {} }'),
 (S, 'if (!isCurrent()) return Outcome.NETWORK\n', ''),
 (S, 'if (generation !== begun) return Outcome.SESSION_RESET\n            if (exchange.credentials) jar.header', 'if (exchange.credentials) jar.header'),
 (S, 'if (exchange.credentials) jar.header(exchange.target, clock()) else ""', 'jar.header(exchange.target, clock())'),
 (S, 'if (generation !== begun) return Outcome.SESSION_RESET\n                    if (exchange.credentials) jar.receive', 'if (exchange.credentials) jar.receive'),
 (S, 'if (generation !== begun) return Outcome.SESSION_RESET\n                    if (exchange.credentials) jar.receive', 'if (generation == null) return Outcome.SESSION_RESET\n                    if (exchange.credentials) jar.receive'),
 (S, 'if (exchange.credentials) jar.receive(', 'jar.receive('),
 (S, '''                synchronized(lock) {
                    if (generation !== begun) return Outcome.SESSION_RESET
                    if (exchange.credentials) jar.receive(exchange.receivedCookies, exchange.target, clock())
                }
                Outcome.result(exchange.read(response))''', '''                val read = exchange.read(response)
                synchronized(lock) {
                    if (generation !== begun) return Outcome.SESSION_RESET
                    if (exchange.credentials) jar.receive(exchange.receivedCookies, exchange.target, clock())
                }
                Outcome.result(read)'''),
 (S, 'catch (_: IOException) {\n            Outcome.NETWORK', 'catch (_: java.net.ProtocolException) {\n            Outcome.NETWORK'),
 (N, 'url.resolve("/") in approved', 'approved.any { it.host == url.host }'),
 (N, 'url.resolve("/") in approved', 'approved.any { it.port == url.port }'),
 (N, 'if (method == "http.resetSession") return answered(session.reset())\n', 'if (method == "http.resetSession") return answered(Outcome.DONE)\n'),
 (N, 'if (url !in origins) return answered(Outcome.DENIED)\n', ''),
 (N, 'if (url !in origins) return answered(Outcome.DENIED)\n', 'if (url !in origins) return answered(Outcome.INVALID_PARAMS)\n'),
 (N, 'CookieTarget(url.host, url.encodedPath)', 'CookieTarget(url.host, "/")'),
 (N, 'CookieTarget(url.host, url.encodedPath)', 'CookieTarget(url.host, url.pathSegments.joinToString("/", "/"))'),
 (N, 'if (call.has("body")) call.getString("body") else null', 'null'),
 (N, 'if (call.has("body")) call.getString("body") else null', 'call.optString("body")'),
 (N, 'if (call.has("body")) call.getString("body") else null', 'call.optString("body").ifEmpty { null }'),
 (N, 'call.getString("credentials") == "include"', 'true'),
 (N, 'call.getString("credentials") == "include"', 'false'),
 (N, 'if (call.has("maxAge")) call.getLong("maxAge") else null', 'null'),
 (N, 'if (stored) Outcome.DONE else Outcome.DENIED', 'Outcome.DONE'),
 (N, '!target.matches(identity) -> Outcome.INVALID_PARAMS\n', ''),
 (N, '!target.matches(identity) -> Outcome.INVALID_PARAMS', '!target.matches(identity) -> Outcome.DONE'),
 (N, 'jar.delete(identity, now) -> Outcome.DONE\n            else -> Outcome.DENIED', 'jar.delete(identity, now) -> Outcome.DONE\n            else -> Outcome.DONE'),
 (N, '.put("hostOnly", identity.hostOnly)', '.put("hostOnly", true).put("protected", false)'),
 (C, '.followRedirects(false)\n        .followSslRedirects(false)\n', ''),
 (C, '.retryOnConnectionFailure(false)\n', ''),
 (C, '.protocols(listOf(Protocol.HTTP_1_1))\n', ''),
 (C, 'if (usable.isEmpty() && offered.isNotEmpty()) throw UncheckedIOException(IOException("only SOCKS proxies"))\n', ''),
 (C, 'throw UncheckedIOException(IOException("only SOCKS proxies"))', 'throw IOException("only SOCKS proxies")'),
 (S, '        } catch (_: UncheckedIOException) {\n            Outcome.NETWORK\n', ''),
]
# This one was only an idea: the order of the queue. A stack in place of the queue.
stack = '''LinkedBlockingQueue()'''
for i, m in enumerate(M):
    if 'AbstractQueueStub' in m[2]:
        M[i] = (S, 'LinkedBlockingQueue()', 'object : LinkedBlockingQueue<Runnable>() { private val order = java.util.concurrent.LinkedBlockingDeque<Runnable>(); override fun offer(e: Runnable) = order.offerFirst(e); override fun take(): Runnable = order.takeFirst(); override fun poll(t: Long, u: TimeUnit): Runnable? = order.pollFirst(t, u); override fun isEmpty() = order.isEmpty() }')
W = desk.S / 'defects'
HTTP = desk.A / 'native-http/src/main/kotlin/org/moonpool/android/http'
def copy(tag, defect=None):
    folder = W / 'src' / tag; folder.mkdir(parents=True)
    files = [*HTTP.glob('*.kt'), desk.A / 'bridge-app/src/main/kotlin/org/moonpool/android/bridge/ServiceCases.kt', desk.HERE / 'Main.kt']
    for f in files:
        t = f.read_text()
        if defect and f.name == defect[0]:
            assert defect[1] in t, (tag, defect[1])
            t = t.replace(defect[1], defect[2], 1)
        t = t.replace('org.moonpool.android.http', f'{tag}.http').replace('package org.moonpool.android.bridge', f'package {tag}.bridge')
        (folder / f.name).write_text(t)
def one(n, number):
    tag = f'm{n:03d}'
    d = W / tag; d.mkdir(exist_ok=True)
    f = desk.Fixture(FILE['cases'])
    places = f.places
    (d / 'in.json').write_text(json.dumps({'file': FILE, 'places': places})); (d / 'out.json').unlink(missing_ok=True)
    try:
        r = subprocess.run(['nice', '-n', '15', 'java', '-Dlimit=16', '-Xmx384m', '-XX:TieredStopAtLevel=1', f'-Djavax.net.ssl.trustStore={STORE}', '-Djavax.net.ssl.trustStorePassword=changeit',
                            '-cp', ':'.join([str(W / f'{number}.jar'), *desk.LIBS]), f'{tag}.bridge.MainKt', str(d / 'in.json'), str(desk.W / 'native/shared/assets/moonpool/public_suffix_list.dat'), str(d / 'out.json')],
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        f.close(); return n, 'no end', []
    f.close()
    if not (d / 'out.json').exists():
        return n, 'stopped: ' + next((l for l in r.stderr.splitlines() if 'no ' in l or 'Exception' in l), '?')[:150], []
    failed = []
    with LOCK:
        V.require = lambda ok, text: ok or failed.append(text)
        try:
            V.outcomes(FILE['cases'], V.Expected(places), desk.compared(json.loads((d / 'out.json').read_text())), 'd')
            V.receipts(FILE['cases'], V.Expected(places), f.receipts, 'd')
        except Exception as e: failed.append(repr(e))
    return n, f'{len(failed)} checks failed', failed
import threading
LOCK = threading.Lock()
if __name__ == '__main__':
    numbers = [int(a) for a in sys.argv[1:]] or list(range(len(M)))
    t = time.time()
    shutil.rmtree(W, ignore_errors=True); W.mkdir()
    FILE = desk.file_for([])
    STORE = desk.trust()
    copy('m999')
    for n in numbers: copy(f'm{n:03d}', M[n])
    tags = [999, *numbers]
    batches = [tags[i:i + 22] for i in range(0, len(tags), 22)]
    missed = []
    with cf.ThreadPoolExecutor(10) as pool:
        runs = []
        for number, batch in enumerate(batches):
            subprocess.run(['nice', '-n', '15', desk.KOTLINC, '-nowarn', '-jvm-target', '17', '-cp', ':'.join([*desk.LIBS, desk.ANDROID]), '-include-runtime', '-d', str(W / f'{number}.jar'),
                            *[str(W / 'src' / f'm{n:03d}') for n in batch]], check=True)
            runs += [pool.submit(one, n, number) for n in batch]
        print(f'compiled {len(numbers)} copies after {time.time() - t:.0f} s', flush=True)
        for n, verdict, failed in (r.result() for r in runs):
            if n == 999: print('without a defect:', verdict, failed[:3], flush=True); continue
            ok = failed or not verdict.startswith('0 ')
            if not ok: missed.append(n)
            print(n, M[n][0], repr(M[n][1][:70]), '->', repr(M[n][2][:60]), ':', 'MISSED' if not ok else verdict, '|', (failed or [''])[0][:110], flush=True)
    print(f'{len(numbers)} defects, missed {missed}, {time.time() - t:.0f} s')
