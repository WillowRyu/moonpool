import { fileURLToPath } from 'node:url';

const path = (relative) => fileURLToPath(new URL(relative, import.meta.url));

export default ({ mode }) => {
  if (mode !== 'host' && mode !== 'client') {
    throw new Error('select the host or client native bundle');
  }

  return {
    resolve: {
      alias: {
        '@moonpool/protocol': path('../packages/protocol/src/index.ts'),
      },
    },
    build: {
      target: 'es2022',
      outDir: path(`./dist/${mode}`),
      emptyOutDir: true,
      minify: false,
      sourcemap: false,
      lib: {
        entry: path(`../packages/${mode}/src/native-entry.ts`),
        name: mode === 'host' ? 'MoonpoolNativeHost' : 'MoonpoolNativeClient',
        formats: ['iife'],
        fileName: () => `${mode}.js`,
      },
    },
  };
};
