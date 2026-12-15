// Flat config. The portal's frontend is plain browser classic scripts — no
// framework, no modules, one window.SF namespace. Keep it strict.
import js from '@eslint/js';

export default [
  js.configs.recommended,
  {
    files: ['js/**/*.js'],
    languageOptions: {
      ecmaVersion: 2026,
      sourceType: 'script',
      globals: {
        // browser
        window: 'readonly', document: 'readonly', location: 'readonly',
        localStorage: 'readonly', navigator: 'readonly', performance: 'readonly',
        requestAnimationFrame: 'readonly', setTimeout: 'readonly',
        clearTimeout: 'readonly', console: 'readonly',
      },
    },
    rules: {
      'no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
    },
  },
  {
    // node --test files: node globals
    files: ['static/tests/**/*.js'],
    languageOptions: {
      ecmaVersion: 2026,
      sourceType: 'module',
      globals: {
        console: 'readonly', process: 'readonly',
        globalThis: 'readonly',
      },
    },
    rules: {
      'no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
    },
  },
  {
    ignores: ['node_modules/**', 'scripts/**'],
  },
];
