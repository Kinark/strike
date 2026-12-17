// Flat config. The panel's frontend is plain browser ES modules — no framework,
// no globals beyond the DOM. Keep it strict: a global used but not listed here
// is an error, so the list is the frontend's whole platform surface.
import js from '@eslint/js';

export default [
  js.configs.recommended,
  {
    files: ['static/js/**/*.js'],
    languageOptions: {
      ecmaVersion: 2026,
      sourceType: 'module',
      globals: {
        // browser
        window: 'readonly', document: 'readonly', location: 'readonly',
        history: 'readonly', localStorage: 'readonly', navigator: 'readonly',
        fetch: 'readonly', URLSearchParams: 'readonly', Event: 'readonly',
        Node: 'readonly', getSelection: 'readonly', AbortController: 'readonly',
        setTimeout: 'readonly', clearTimeout: 'readonly', queueMicrotask: 'readonly',
        requestAnimationFrame: 'readonly', matchMedia: 'readonly', CSS: 'readonly',
        URL: 'readonly', FormData: 'readonly', DOMException: 'readonly',
        Element: 'readonly', HTMLElement: 'readonly', HTMLTextAreaElement: 'readonly',
        ResizeObserver: 'readonly',
        Blob: 'readonly',
      },
    },
    rules: {
      'no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
    },
  },
  {
    // node --test files: same module rules plus node globals
    files: ['static/tests/**/*.js'],
    languageOptions: {
      ecmaVersion: 2026,
      sourceType: 'module',
      globals: {
        console: 'readonly', process: 'readonly',
        localStorage: 'writable', // the stub this file itself installs
      },
    },
  },
  {
    ignores: ['local/**', 'node_modules/**'],
  },
];
