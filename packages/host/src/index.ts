/**
 * @moonpool/host — kernel host: request dispatch and scope enforcement.
 *
 * Pure by design: nothing here may import a platform API (CLAUDE.md, SPEC §3).
 *
 * The kernel owns initialization, request routing, and permission checks.
 * The embedding application supplies the actual capability implementations.
 */

import type {
  HostInfo,
  HostNotification,
  JsonRpcResponse,
  JsonValue,
  MiniAppManifest,
  PortalEnvironment,
  ProfileGetResult,
  StorageGetResult,
  StorageSetValue,
  Transport,
} from '@moonpool/protocol';
import {
  ERROR_CODES,
  HTTP_METHODS,
  hasOnlyParamKeys,
  isDocumentGeneration,
  isStorageDeleteParams,
  isStorageGetParams,
  isStorageSetParams,
  NATIVE_PROTOCOL_VERSION,
  NativeTextLimitError,
  PORTAL_METHODS,
  PORTAL_NAMESPACE,
  PROFILE_METHODS,
  PROTOCOL_VERSION,
  STORAGE_METHODS,
} from '@moonpool/protocol';

import { inspectIncomingRequest, isJsonParams } from './incoming-request';
import {
  type CapabilityReply,
  isNativeServiceMethod,
  type NativeServiceMethod,
  type NativeServiceOutcome,
  type NativeServiceProvider,
  prepareNativeServiceParams,
  projectNativeServiceOutcome,
} from './native-service';
import { createNotificationSender, type HostConnection } from './notifications';

export { parseManifest } from './manifest';
export { ManifestError } from './manifest-fields';
export type {
  NativeServiceMethod,
  NativeServiceOutcome,
  NativeServiceProvider,
} from './native-service';
export type { HostConnection } from './notifications';

/**
 * The only host-environment global this package touches. Declared narrowly
 * on purpose, the way the client declares `setTimeout`: adding "DOM" or
 * @types/node to typecheck it would also make `window`/`process` compile
 * inside a package that must stay portable. WHATWG-defined; present in every
 * browser and in Node.
 */
declare const queueMicrotask: (callback: () => void) => void;

/**
 * SPEC §6.3 `profile.*`, supplied by the embedding host. The kernel never
 * knows who the user is; it checks the scope, then asks.
 */
export interface ProfileProvider {
  get(): Promise<ProfileGetResult>;
}

/**
 * SPEC §6.3 — thrown by a storage provider that refuses a change and keeps what
 * was stored: the entry is above the host's limit, or there is no room for the
 * change, in the app's limit or on the device. The mini app is told which.
 */
export class StorageRefusal extends Error {
  readonly reason: 'entryTooLarge' | 'storageFull';

  constructor(reason: StorageRefusal['reason']) {
    super(reason);
    this.name = 'StorageRefusal';
    this.reason = reason;
  }
}

const storageRefusals = {
  entryTooLarge: {
    code: ERROR_CODES.INVALID_PARAMS,
    message: 'the entry is larger than this host allows',
  },
  storageFull: {
    code: ERROR_CODES.HOST_UNAVAILABLE,
    message: 'there is no room for this change',
    data: { reason: 'storageFull' },
  },
};

/**
 * SPEC §6.3 — storage supplied by the embedding host, async per §9.5.
 * The kernel passes its manifest's app id separately from the caller's key
 * (ADR 0003). The provider MUST partition data by that id; receiving the
 * argument alone does not enforce isolation. Storage layout and platform
 * APIs belong in this implementation, outside the pure kernel (SPEC §3).
 * A change may fail with {@link StorageRefusal}.
 */
export interface StorageProvider {
  /**
   * The longest key that an entry can have, in UTF-16 code units. The kernel asks for no longer one and answers at
   * once. Without this every key is possible.
   */
  readonly longestKey?: number;
  /** Return the app's stored value, or null only when its key is absent (ADR 0004). */
  get(miniAppId: string, key: string): Promise<JsonValue>;
  /** Resolve after the write completes; the kernel then sends the empty success result. */
  set(miniAppId: string, key: string, value: StorageSetValue): Promise<void>;
  /** Resolve after deletion completes; the kernel then sends the empty success result. */
  delete(miniAppId: string, key: string): Promise<void>;
}

/**
 * Capability handlers, one slot per §6.3 namespace — the "Capability
 * handlers" layer of SPEC §3. A slot the host leaves empty answers `-32001`.
 * These are executable implementations. Their presence does not grant the
 * caller permission: grantedScopes is checked separately at dispatch (§9.3).
 */
export interface HostCapabilities {
  profile?: ProfileProvider;
  storage?: StorageProvider;
  nativeService?: NativeServiceProvider;
}

export interface HostConfig {
  hostInfo: HostInfo;
  /** Parsed `moonpool.json` of the mini app this connection serves (SPEC §7). */
  manifest: MiniAppManifest;
  /**
   * Scopes the host actually grants. The handshake reports the intersection
   * of this and `manifest.permissions` as `grantedScopes` (SPEC §5).
   */
  grantedScopes: string[];
  environment: PortalEnvironment;
  /** The scoped capabilities this host implements. A host MAY offer none. */
  capabilities?: HostCapabilities;
}

export interface Host {
  /** Attach one Portal's bridge and return its notification sender (SPEC §6.4). */
  connect(transport: Transport, options?: HostConnectionOptions): HostConnection;
}

export interface HostConnectionOptions {
  /** SPEC §5.2 — supplied by the trusted host owner after admitting this document. */
  documentBinding?: {
    documentGeneration: string;
    isActive(): boolean;
  };
  /**
   * SPEC §6.2 / ADR 0019 — invoked after submitting dismissal acceptance.
   * Bind to this Portal; keep teardown idempotent and replacement-safe.
   * Failure is reported on the host only, after the one success response.
   */
  onCloseRequested?: (reason?: string) => Promise<void>;
}

// The replies to what a provider has answered. They are made here and not at dispatch, where a function would hold the
// params of its request for as long as the provider works (ADR 0064).
const emptyReply = (): CapabilityReply => ({ result: {} });
const storedValueReply = (value: JsonValue): CapabilityReply => ({
  result: { value } satisfies StorageGetResult,
});
const serviceReply = (method: NativeServiceMethod) => (outcome: NativeServiceOutcome) =>
  projectNativeServiceOutcome(method, outcome);

function profileReply(profile: ProfileGetResult): CapabilityReply {
  // Allowlist public fields; never forward the provider's full user record.
  const result: ProfileGetResult = { displayName: profile.displayName };
  if (profile.avatarUrl !== undefined) {
    result.avatarUrl = profile.avatarUrl;
  }
  return { result };
}

/** Whether no entry can have this key, so that there is none to read and none to delete. */
const isImpossibleKey = ({ longestKey }: StorageProvider, key: string) =>
  longestKey !== undefined && key.length > longestKey;

/** SPEC §4.8.1 — whether an error may repeat this name. A long one would turn a large request into a large answer. */
const isRepeatable = (name: string) => name.length <= 100;

export function createHost(config: HostConfig): Host {
  return {
    connect(transport, options = {}) {
      const binding = options.documentBinding;
      const generation = binding?.documentGeneration;
      const native = config.manifest.protocolVersion === NATIVE_PROTOCOL_VERSION;
      if (
        native
          ? !isDocumentGeneration(generation) || typeof binding?.isActive !== 'function'
          : binding !== undefined
      ) {
        throw new TypeError('document binding does not match the registered protocol profile');
      }
      const protocolVersion = native ? NATIVE_PROTOCOL_VERSION : PROTOCOL_VERSION;
      let retired = false;

      function isActive(): boolean {
        if (binding === undefined) {
          return true;
        }
        if (retired) {
          return false;
        }
        try {
          if (binding.isActive() === true) {
            return !retired;
          }
        } catch {
          // Failed verification retires this binding as well.
        }
        retired = true;
        return false;
      }

      function send(frame: JsonRpcResponse | HostNotification): boolean {
        if (!isActive()) {
          return false;
        }
        transport.send(
          generation === undefined ? frame : { ...frame, documentGeneration: generation },
        );
        return true;
      }

      let initialized = false;
      // SPEC §4.1 / §5.1: largest id consumed by this connection's current document.
      let lastRequestId = 0;

      // SPEC §5: "grantedScopes is the authoritative permission set for the
      // connection" — the intersection of what the manifest declares and what
      // this host grants. Computed once per connection: it is origin-scoped
      // consent, so a repeat handshake (§5.1) MUST NOT touch it.
      const grantedScopes = config.manifest.permissions.filter((scope) => {
        return config.grantedScopes.includes(scope);
      });

      /**
       * SPEC §4.2 / ADR 0006 — reply once when params contains unsupported names.
       * Call from a known method's branch, after any required scope check.
       * Returns true after rejection so the caller can stop before provider access.
       */
      function rejectUnknownParams(
        id: number,
        params: JsonValue | undefined,
        allowedKeys: readonly string[],
      ): boolean {
        if (hasOnlyParamKeys(params, allowedKeys)) {
          return false;
        }

        send({
          jsonrpc: '2.0',
          id,
          error: {
            code: ERROR_CODES.INVALID_PARAMS,
            message: 'params contains unsupported fields',
          },
        });
        return true;
      }

      function rejectNonJsonParams(id: number): void {
        send({
          jsonrpc: '2.0',
          id,
          error: {
            code: ERROR_CODES.INVALID_PARAMS,
            message: 'params must contain only JSON data',
          },
        });
      }

      async function invokeCloseRequested(
        handler: (reason?: string) => Promise<void>,
        reason: string | undefined,
      ): Promise<void> {
        try {
          await handler(reason);
        } catch (error) {
          // Acceptance was already sent. Keep diagnostics on the host and
          // never send a second response or expose the embedder's exception.
          queueMicrotask(() => {
            throw error;
          });
        }
      }

      /**
       * SPEC §4.4 / §6.3: one awaited provider call, one projected reply, and
       * one host-only report on failure. Call through a closure so methods
       * retain their provider instance; grants/params stay in dispatch below.
       * This function is not `async`, because it would hold the closure and
       * with it the params until the provider has answered (ADR 0064).
       */
      function invokeCapability<T>(
        id: number,
        method: string,
        operation: () => Promise<T>,
        project: (value: T) => CapabilityReply,
      ): void {
        if (!isActive()) {
          return;
        }
        let answer: Promise<T>;
        try {
          answer = operation();
        } catch (error) {
          replyToFailure(id, method, error);
          return;
        }
        void replyToAnswer(id, method, answer, project);
      }

      async function replyToAnswer<T>(
        id: number,
        method: string,
        answer: Promise<T>,
        project: (value: T) => CapabilityReply,
      ): Promise<void> {
        try {
          const value = await answer;
          if (!isActive()) {
            return;
          }
          send({ jsonrpc: '2.0', id, ...project(value) });
        } catch (error) {
          replyToFailure(id, method, error);
        }
      }

      function replyToFailure(id: number, method: string, error: unknown): void {
        if (error instanceof StorageRefusal) {
          send({ jsonrpc: '2.0', id, error: storageRefusals[error.reason] });
          return;
        }
        // SPEC §4.8.1: the service has answered, with more than one text may hold.
        if (error instanceof NativeTextLimitError && method === HTTP_METHODS.REQUEST) {
          send({
            jsonrpc: '2.0',
            id,
            ...projectNativeServiceOutcome(method, { kind: 'network' }),
          });
          return;
        }
        send({
          jsonrpc: '2.0',
          id,
          error: {
            code: ERROR_CODES.INTERNAL_ERROR,
            message: `${method} failed inside the host`,
          },
        });
        // The caller receives only a fixed error. Preserve the original
        // failure on the host, after submitting the error response.
        queueMicrotask(() => {
          throw error;
        });
      }

      transport.onMessage((message: unknown) => {
        if (!isActive()) {
          return;
        }
        const incoming = inspectIncomingRequest(message, generation);
        // SPEC §4.1: reject the whole array before notifications or session state.
        // There is no single request id; never dispatch members or echo one of theirs.
        if (incoming.kind === 'batch') {
          const response: JsonRpcResponse = {
            jsonrpc: '2.0',
            id: null,
            error: {
              code: ERROR_CODES.INVALID_REQUEST,
              message: 'batch requests are not supported',
            },
          };
          send(response);
          return;
        }

        if (incoming.kind === 'unaddressable') {
          // SPEC §4.2: no safely recovered own numeric data id. Notifications
          // and unaddressable values stay silent without evaluating getters.
          return;
        }

        const { id, header, params } = incoming;
        const validEnvelope = header !== undefined && incoming.envelopeIsJson;

        // In 0.1 a well-shaped initialize starts a new document sequence.
        // In 0.2 that boundary is the trusted document binding at connect.
        if (
          !native &&
          validEnvelope &&
          header.method === PORTAL_METHODS.INITIALIZE &&
          incoming.paramsShapeValid
        ) {
          lastRequestId = 0;
        }

        if (Number.isInteger(id) && id > 0) {
          if (id <= lastRequestId) {
            // Never echo an ambiguous id: an earlier provider may still be running.
            const response: JsonRpcResponse = {
              jsonrpc: '2.0',
              id: null,
              error: {
                code: ERROR_CODES.INVALID_REQUEST,
                message: 'request ids must increase within a document',
              },
            };
            send(response);
            return;
          }
          // Reserve before validation/dispatch, including failures and async work.
          lastRequestId = id;
        }

        // SPEC §4.2 / ADR 0005 — distinguish a malformed envelope from bad params.
        // Neither check may reach handshake processing or a capability provider.
        if (!validEnvelope) {
          send({
            jsonrpc: '2.0',
            id: Number.isFinite(id) ? id : null,
            error: {
              code: ERROR_CODES.INVALID_REQUEST,
              message:
                'malformed request: expected a JSON envelope with valid jsonrpc, id, and method',
            },
          });
          return;
        }

        if (!incoming.paramsShapeValid) {
          send({
            jsonrpc: '2.0',
            id,
            error: {
              code: ERROR_CODES.INVALID_PARAMS,
              message: 'params must be an object or omitted',
            },
          });
          return;
        }

        const { method } = header;

        if (method === PORTAL_METHODS.INITIALIZE) {
          // Only 0.1 starts a new negotiation on repeat initialize (§5.1–§5.2).
          if (!native) {
            initialized = false;
          }
          if (!isJsonParams(params)) {
            rejectNonJsonParams(id);
            return;
          }

          // SPEC §4.2 — initialization accepts only its declared version input.
          if (rejectUnknownParams(id, params, ['protocolVersion'])) {
            return;
          }

          const requested = params?.protocolVersion;

          // SPEC §5 / ADR 0007 — validate the input type before version negotiation.
          // Missing params or a missing field yields undefined. Reject without
          // converting numbers, arrays, or other values into strings.
          if (typeof requested !== 'string') {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.INVALID_PARAMS,
                message: 'portal.initialize requires a string protocolVersion',
              },
            });
            return;
          }

          if (requested !== protocolVersion) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.PROTOCOL_VERSION_UNSUPPORTED,
                message: `unsupported protocolVersion; this host speaks ${protocolVersion}`,
              },
            });
            return;
          }

          initialized = true;
          send({
            jsonrpc: '2.0',
            id,
            result: {
              protocolVersion,
              miniApp: { id: config.manifest.id, version: config.manifest.version },
              host: { ...config.hostInfo },
              grantedScopes: [...grantedScopes],
              environment: { ...config.environment },
            },
          });
          return;
        }

        if (!initialized) {
          send({
            jsonrpc: '2.0',
            id,
            error: {
              code: ERROR_CODES.NOT_INITIALIZED,
              message: 'portal.initialize must be the first request on the connection',
            },
          });
          return;
        }

        // SPEC §9.3 — scope enforcement at dispatch. The namespace IS the
        // scope (§6.1). Checked before the method lookup, so a namespace the
        // connection was not granted answers -32000 for every name, real or
        // not: it cannot be enumerated. Only `portal` is exempt (§6.2), and
        // only by exact match.
        const namespace = method.split('.')[0] ?? '';
        if (namespace !== PORTAL_NAMESPACE && !grantedScopes.includes(namespace)) {
          send({
            jsonrpc: '2.0',
            id,
            error: {
              code: ERROR_CODES.PERMISSION_DENIED,
              ...(isRepeatable(namespace)
                ? {
                    message: `scope '${namespace}' not granted to this mini app`,
                    data: { scope: namespace },
                  }
                : { message: 'scope not granted to this mini app' }),
            },
          });
          return;
        }

        // SPEC §4.2 / ADR 0016: grants precede deep params inspection, which
        // precedes lookup and provider access, including for unknown methods.
        if (!isJsonParams(params)) {
          rejectNonJsonParams(id);
          return;
        }

        if (method === PORTAL_METHODS.PING) {
          // SPEC §4.2 — this method defines no params members.
          if (rejectUnknownParams(id, params, [])) {
            return;
          }

          send({ jsonrpc: '2.0', id, result: { pong: true } });
          return;
        }

        if (method === PORTAL_METHODS.CLOSE) {
          if (rejectUnknownParams(id, params, ['reason'])) {
            return;
          }
          const reason = params?.reason;
          if (reason !== undefined && typeof reason !== 'string') {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.INVALID_PARAMS,
                message: 'portal.close reason must be a string when provided',
              },
            });
            return;
          }

          const handler = options.onCloseRequested;
          if (handler === undefined) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.CAPABILITY_UNAVAILABLE,
                message: 'portal.close is not available on this host',
              },
            });
            return;
          }

          // Submission precedes teardown, but does not confirm peer receipt.
          // If send throws, do not invoke dismissal or attempt another reply.
          if (send({ jsonrpc: '2.0', id, result: {} })) {
            void invokeCloseRequested(handler, reason);
          }
          return;
        }

        if (native && isNativeServiceMethod(method)) {
          const input = prepareNativeServiceParams(method, params);
          if (input === undefined) {
            send({
              jsonrpc: '2.0',
              id,
              error: { code: ERROR_CODES.INVALID_PARAMS, message: 'Invalid params' },
            });
            return;
          }
          const provider = config.capabilities?.nativeService;
          if (provider === undefined) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.CAPABILITY_UNAVAILABLE,
                message: 'Capability unavailable',
              },
            });
            return;
          }
          const appId = config.manifest.id;
          invokeCapability(
            id,
            method,
            () => provider.invoke(appId, method, input),
            serviceReply(method),
          );
          return;
        }

        if (method === PROFILE_METHODS.GET) {
          // SPEC §4.2 — this method defines no params members.
          if (rejectUnknownParams(id, params, [])) {
            return;
          }

          const provider = config.capabilities?.profile;
          if (provider === undefined) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.CAPABILITY_UNAVAILABLE,
                message: `${method} is not available on this host`,
              },
            });
            return;
          }
          invokeCapability(id, method, () => provider.get(), profileReply);
          return;
        }

        // SPEC §9.3 / §9.6 — the scope gate above must run first, then
        // required params are checked before provider availability or access.
        // The provider receives only the validated key plus the host's id.
        if (method === STORAGE_METHODS.GET) {
          // SPEC §4.2 / ADR 0003 — only the key comes from the caller.
          if (rejectUnknownParams(id, params, ['key'])) {
            return;
          }

          if (!isStorageGetParams(params)) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.INVALID_PARAMS,
                message: 'storage.get requires a string key',
              },
            });
            return;
          }

          const provider = config.capabilities?.storage;
          if (provider === undefined) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.CAPABILITY_UNAVAILABLE,
                message: `${method} is not available on this host`,
              },
            });
            return;
          }

          if (isImpossibleKey(provider, params.key)) {
            send({ jsonrpc: '2.0', id, ...storedValueReply(null) });
            return;
          }
          invokeCapability(
            id,
            method,
            // ADR 0003: identity stays host-selected and separate from the key.
            () => provider.get(config.manifest.id, params.key),
            storedValueReply,
          );
          return;
        }

        // ADR 0004 — reject a missing/null value before any mutation so a
        // rejected write leaves existing data intact. Preserve the same
        // scope → params → availability → invocation order as storage.get.
        if (method === STORAGE_METHODS.SET) {
          // SPEC §4.2 — check names here; value contents remain application data.
          if (rejectUnknownParams(id, params, ['key', 'value'])) {
            return;
          }

          if (!isStorageSetParams(params)) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.INVALID_PARAMS,
                message: 'storage.set requires a string key and a non-null JSON value',
              },
            });
            return;
          }

          const provider = config.capabilities?.storage;
          if (provider === undefined) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.CAPABILITY_UNAVAILABLE,
                message: `${method} is not available on this host`,
              },
            });
            return;
          }

          invokeCapability(
            id,
            method,
            () => provider.set(config.manifest.id, params.key, params.value),
            emptyReply,
          );
          return;
        }

        // SPEC §9.3 / §9.6 — the scope gate above runs first.
        // Validate the key before checking availability or invoking deletion.
        if (method === STORAGE_METHODS.DELETE) {
          // SPEC §4.2 / ADR 0003 — only the key comes from the caller.
          if (rejectUnknownParams(id, params, ['key'])) {
            return;
          }

          if (!isStorageDeleteParams(params)) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.INVALID_PARAMS,
                message: 'storage.delete requires a string key',
              },
            });
            return;
          }

          const provider = config.capabilities?.storage;

          if (provider === undefined) {
            send({
              jsonrpc: '2.0',
              id,
              error: {
                code: ERROR_CODES.CAPABILITY_UNAVAILABLE,
                message: `${method} is not available on this host`,
              },
            });
            return;
          }

          if (isImpossibleKey(provider, params.key)) {
            send({ jsonrpc: '2.0', id, ...emptyReply() });
            return;
          }
          invokeCapability(
            id,
            method,
            () => provider.delete(config.manifest.id, params.key),
            emptyReply,
          );
          return;
        }

        send({
          jsonrpc: '2.0',
          id,
          error: {
            code: ERROR_CODES.METHOD_NOT_FOUND,
            message: isRepeatable(method) ? `unknown method: ${method}` : 'unknown method',
          },
        });
      });
      return createNotificationSender((frame) => {
        if (!native || initialized) {
          send(frame);
        }
      });
    },
  };
}
