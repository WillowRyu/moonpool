/**
 * @moonpool/client — kernel client: JSON-RPC encoding, promise correlation,
 * timeout, error mapping. Runs inside the mini app.
 *
 * Pure by design: nothing here may import a platform API (CLAUDE.md, SPEC §3).
 *
 * Correlates replies with pending requests, applies a timeout to each request,
 * rejects calls on terminal local close, and cleans up failed sends (SPEC §4.5–§4.7).
 * Delivers known host notifications to isolated local subscribers (SPEC §6.4).
 */
import {
  ERROR_CODES,
  hasDocumentGeneration,
  type InitializeResult,
  isDocumentGeneration,
  isJsonRpcResponse,
  type JsonRpcRequest,
  type JsonValue,
  NATIVE_PROTOCOL_VERSION,
  PORTAL_METHODS,
  PROTOCOL_VERSION,
  type Transport,
} from '@moonpool/protocol';
import { createNotificationSubscriptions, type NotificationListener } from './notifications';

export type { NotificationListener } from './notifications';

/**
 * The timers this module needs. Declared narrowly on purpose: adding "DOM"
 * or @types/node to typecheck these would also make
 * `window`/`process` compile inside a package that must stay portable.
 */
declare const setTimeout: (handler: () => void, timeoutMs: number) => unknown;
declare const clearTimeout: (handle: unknown) => void;

/** SPEC §4.5 — every request is on a clock; this is how long it runs by default. */
const DEFAULT_TIMEOUT_MS = 30_000;

/** What a rejected bridge call hands the mini app: the SPEC §4.4 code survives the trip. */
export class MoonpoolError extends Error {
  readonly code: number;
  readonly data?: JsonValue;

  constructor(code: number, message: string, data?: JsonValue) {
    super(message);
    this.name = 'MoonpoolError';
    this.code = code;
    this.data = data;
  }
}

/**
 * SPEC §4.8.1 — what a native document puts in front of its transport, because its requests have limits.
 * It counts a request until the response arrives, also if the client has given it up before.
 */
export interface RequestGate {
  /** Sends the request, or returns why it does not. Throws like a transport that cannot send. */
  send(request: JsonRpcRequest): { code: number; message: string } | undefined;
  /** A response for this id has arrived. */
  answered(id: number): void;
}

export interface ClientConfig {
  transport: Transport;
  /** Protocol version to request; defaults to the version for this binding. */
  protocolVersion?: string;
  /** Host-issued generation from trusted native bootstrap, SPEC §5.2. */
  documentGeneration?: string;
  /** Per-request timeout in milliseconds. Defaults to 30_000 (SPEC §4.5). */
  timeoutMs?: number;
  /** Sends the requests in place of the transport, within the limits of a native document. */
  gate?: RequestGate;
}

export interface MoonpoolClient {
  /** SPEC §5 — performs the handshake. MUST be the first request on the connection. */
  initialize(): Promise<InitializeResult>;
  /** Calls a capability, e.g. `call('profile.get')`. */
  call(method: string, params?: Record<string, JsonValue>): Promise<unknown>;
  /** Subscribe to known §6.4 notifications locally; returns an idempotent unsubscribe. */
  onNotification(listener: NotificationListener): () => void;
  /** Terminal local close. Repeated calls do nothing (SPEC §4.6). */
  close(): void;
}

/** One in-flight request: the promise's settle functions, parked until its reply lands. */
interface Pending {
  resolve: (value: unknown) => void;
  reject: (reason: unknown) => void;

  /** Handle of the §4.5 timer, cleared the moment the request settles. */
  timer: unknown;
}

export function createClient(config: ClientConfig): MoonpoolClient {
  const { transport, documentGeneration, gate } = config;
  if (documentGeneration !== undefined && !isDocumentGeneration(documentGeneration)) {
    throw new TypeError('invalid native document generation');
  }
  const protocolVersion =
    config.protocolVersion ??
    (documentGeneration === undefined ? PROTOCOL_VERSION : NATIVE_PROTOCOL_VERSION);

  /** id → the promise waiting on it. A Map, not an object: ids arrive from off-connection. */
  const pending = new Map<number, Pending>();
  const notifications = createNotificationSubscriptions();
  let closed = false;
  /** SPEC §4.1: ids are positive integers, unique per connection. */
  let nextId = 1;
  const timeoutMs = config.timeoutMs ?? DEFAULT_TIMEOUT_MS;

  // One return desk for the whole connection, registered once.
  const unsubscribe = transport.onMessage((message: unknown) => {
    // An adapter may still hold a callback queued before unsubscribe.
    if (closed) {
      return;
    }
    if (documentGeneration !== undefined && !hasDocumentGeneration(message, documentGeneration)) {
      return;
    }
    // Reject invalid data before it can consume a pending call or its timer.
    if (!isJsonRpcResponse(message)) {
      // Notifications never reach the pending Map; unknown/malformed ones are ignored.
      notifications.dispatch(message);
      return;
    }

    // JSON-RPC §5: an uncorrelated error cannot settle any numeric request.
    if (message.id === null) {
      return;
    }
    gate?.answered(message.id);

    const entry = pending.get(message.id);
    if (entry === undefined) {
      // SPEC §4.5: a reply to an unknown or already-settled id is ignored.
      return;
    }
    pending.delete(message.id);
    clearTimeout(entry.timer);

    const error = message.error;
    if (error !== undefined) {
      entry.reject(new MoonpoolError(error.code, error.message, error.data));
      return;
    }

    entry.resolve(message.result);
  });

  function request(method: string, params?: Record<string, JsonValue>): Promise<unknown> {
    if (closed) {
      return Promise.reject(
        new MoonpoolError(ERROR_CODES.CONNECTION_CLOSED, 'the bridge connection is closed'),
      );
    }
    const id = nextId++;

    return new Promise<unknown>((resolve, reject) => {
      const timer = setTimeout(() => {
        // SPEC §4.5: discard the entry first, so a late reply for this id
        // finds nothing to settle and is ignored.
        pending.delete(id);
        reject(
          new MoonpoolError(ERROR_CODES.TIMEOUT, `no response to ${method} within ${timeoutMs} ms`),
        );
      }, timeoutMs);

      pending.set(id, { resolve, reject, timer });

      const frame: JsonRpcRequest & { documentGeneration?: string } = {
        jsonrpc: '2.0',
        id,
        method,
      };
      if (documentGeneration !== undefined) {
        frame.documentGeneration = documentGeneration;
      }
      if (params !== undefined) {
        frame.params = params;
      }

      let refusal: ReturnType<RequestGate['send']>;
      try {
        if (gate === undefined) {
          transport.send(frame);
        } else {
          refusal = gate.send(frame);
        }
      } catch {
        // Delivery may have happened before the throw: never retry or reuse the id.
        fail(id, ERROR_CODES.INTERNAL_ERROR, 'failed to send the bridge request', {
          phase: 'send',
        });
        return;
      }
      if (refusal !== undefined) {
        fail(id, refusal.code, refusal.message);
      }
    });
  }

  /** Rejects a request whose sending has ended without success. */
  function fail(id: number, code: number, message: string, data?: JsonValue): void {
    // A synchronous response or close may already have consumed this entry.
    const failed = pending.get(id);
    if (failed === undefined) {
      return;
    }
    pending.delete(id);
    clearTimeout(failed.timer);
    failed.reject(new MoonpoolError(code, message, data));
  }

  return {
    async initialize() {
      const result = await request(PORTAL_METHODS.INITIALIZE, { protocolVersion });
      // Asymmetric trust: the host is the trusted end of this bridge, so its
      // handshake result is taken at its word. Validating it is future work.
      return result as InitializeResult;
    },
    call(method, params) {
      return request(method, params);
    },
    onNotification(listener) {
      if (closed) {
        return () => {};
      }
      return notifications.subscribe(listener);
    },
    close() {
      if (closed) {
        return;
      }
      // External cleanup may reenter the client; make closure terminal first.
      closed = true;
      notifications.clear();

      // SPEC §4.6: nothing may stay pending across a close. Snapshot and clear
      // before settling — the same discard-then-settle order as the return
      // desk and the timeout path.
      const abandoned = [...pending.values()];
      pending.clear();

      for (const entry of abandoned) {
        clearTimeout(entry.timer);
        entry.reject(
          new MoonpoolError(
            ERROR_CODES.CONNECTION_CLOSED,
            'the bridge connection was closed before the host answered',
          ),
        );
      }

      // Both cleanup operations get one attempt, even if either throws.
      // A separate flag preserves a thrown undefined as an actual failure.
      let cleanupFailed = false;
      let cleanupError: unknown;
      try {
        unsubscribe();
      } catch (error) {
        cleanupFailed = true;
        cleanupError = error;
      }
      try {
        transport.close();
      } catch (error) {
        if (!cleanupFailed) {
          cleanupFailed = true;
          cleanupError = error;
        }
      }
      if (cleanupFailed) {
        throw cleanupError;
      }
    },
  };
}
