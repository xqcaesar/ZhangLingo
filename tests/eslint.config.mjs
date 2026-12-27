import js from '@eslint/js';
import globals from 'globals';
export default [
  js.configs.recommended,
  {
    files: ['static/**/*.js'],
    languageOptions: { globals: globals.browser },
    rules: {
      'no-unreachable-loop': 'error',
      'no-constant-condition': 'error',
      'no-unused-vars': ['error', { args: 'after-used', caughtErrors: 'none', argsIgnorePattern: '^_' }],
    },
  },
  { files: ['tests/**/*.{mjs,cjs}'], languageOptions: { globals: { ...globals.node, ...globals.browser } } },
];
