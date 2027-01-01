import {
  type createNativeTextEndpoint,
  ERROR_CODES,
  NativeTextLimitError,
} from '@moonpool/protocol';
import type { RequestGate } from './index';

/** Requests of one kind that a document has sent and the host has not answered. */
type Group = {
  requests: number;
  units: number;
  readonly most: { requests: number; units: number };
};

/**
 * SPEC §4.8.1 — sends the requests of one document while they are within its limits. The host drops what is beyond
 * them without an answer, so a caller who is not told here would wait for its timeout.
 */
export function createRequestGate(
  endpoint: Pick<ReturnType<typeof createNativeTextEndpoint>, 'encode' | 'sendText'>,
): RequestGate {
  // A mini app that has used up the other group can still close itself.
  const portal: Group = { requests: 0, units: 0, most: { requests: 100, units: 1_048_576 } };
  const others: Group = { requests: 0, units: 0, most: { requests: 1_000, units: 8_388_608 } };
  const unanswered = new Map<number, { group: Group; units: number }>();

  function answered(id: number): void {
    const request = unanswered.get(id);
    if (request !== undefined) {
      unanswered.delete(id);
      request.group.requests -= 1;
      request.group.units -= request.units;
    }
  }

  return {
    answered,
    send(request) {
      let text: string;
      try {
        text = endpoint.encode(request);
      } catch (error) {
        if (error instanceof NativeTextLimitError) {
          return { code: ERROR_CODES.INVALID_PARAMS, message: 'the request is too large' };
        }
        throw error;
      }

      const units = text.length;
      const group = /^portal\./u.test(request.method) ? portal : others;
      if (group.requests + 1 > group.most.requests || group.units + units > group.most.units) {
        return { code: ERROR_CODES.RATE_LIMITED, message: 'too many requests are waiting' };
      }
      // Before it is sent, because the answer may come from inside `sendText`.
      group.requests += 1;
      group.units += units;
      unanswered.set(request.id, { group, units });
      try {
        endpoint.sendText(text);
      } catch (error) {
        answered(request.id);
        throw error;
      }
      return undefined;
    },
  };
}
