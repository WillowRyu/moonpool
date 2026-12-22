import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { ManifestError, parseManifest } from '../src/index';

// The native loaders read `moonpool.json` themselves to select the app id and entry.
// The same vectors run on the devices; every side must agree with this parser,
// including which rule refuses an invalid manifest. Both platforms run T38's; T39
// adds those where Swift's grapheme-based text handling could differ.
interface Vectors {
  manifests: {
    name: string;
    text: string;
    valid: boolean;
    id?: string;
    entry?: string;
    field?: string;
  }[];
}

function read(path: string) {
  const url = new URL(`../../../native/${path}`, import.meta.url);
  return (JSON.parse(readFileSync(url, 'utf8')) as Vectors).manifests;
}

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

describe.each([
  ['T38', 'android/loader-app/src/main/assets/t38-vectors.json'],
  ['T39', 'ios/LoaderApp/Fixtures/t39-vectors.json'],
])('%s manifest vectors agree with the shared parser (SPEC §7)', (_task, path) => {
  it.each(read(path))('$name', (vector) => {
    const expected = vector.valid
      ? { valid: true, id: vector.id, entry: vector.entry }
      : { valid: false, field: vector.field };
    expect(outcome(vector.text)).toEqual(expected);
  });
});
