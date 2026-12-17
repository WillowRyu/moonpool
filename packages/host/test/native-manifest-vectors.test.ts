import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { ManifestError, parseManifest } from '../src/index';

// T38: the Android loader reads `moonpool.json` natively to select the app id and
// entry. The same vectors run on the device; both sides must agree with this parser,
// including which rule refuses an invalid manifest.
const vectors = JSON.parse(
  readFileSync(
    new URL('../../../native/android/loader-app/src/main/assets/t38-vectors.json', import.meta.url),
    'utf8',
  ),
) as {
  manifests: {
    name: string;
    text: string;
    valid: boolean;
    id?: string;
    entry?: string;
    field?: string;
  }[];
};

function outcome(text: string) {
  try {
    const manifest = parseManifest(text);
    return { valid: true, id: manifest.id, entry: manifest.entry };
  } catch (error) {
    if (!(error instanceof ManifestError)) {
      throw error;
    }
    return { valid: false, field: error.field };
  }
}

describe('T38 manifest vectors agree with the shared parser (SPEC §7)', () => {
  it.each(vectors.manifests)('$name', (vector) => {
    const expected = vector.valid
      ? { valid: true, id: vector.id, entry: vector.entry }
      : { valid: false, field: vector.field };
    expect(outcome(vector.text)).toEqual(expected);
  });
});
