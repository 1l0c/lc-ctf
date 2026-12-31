import pluginVue from 'eslint-plugin-vue'
import vueTsEslintConfig from '@vue/eslint-config-typescript'
import eslintConfigPrettier from 'eslint-config-prettier'
import vueI18n from '@intlify/eslint-plugin-vue-i18n'

export default [
  {
    ignores: [
      'node_modules/**',
      '.nuxt/**',
      '.output/**',
      '.data/**',
      'dist/**',
      'coverage/**',
      'app/graphql/types.ts',
    ],
  },
  { files: ['**/*.{js,mjs,ts,vue}'] },
  ...pluginVue.configs['flat/recommended'],
  ...vueTsEslintConfig(),
  // Every user-facing string goes through a translation key (en only for now).
  ...vueI18n.configs['flat/recommended'],
  eslintConfigPrettier,
  {
    settings: {
      'vue-i18n': {
        localeDir: './i18n/messages/*.json',
        messageSyntaxVersion: '^10.0.0',
      },
    },
    rules: {
      'vue/multi-word-component-names': 'off',
      // v-html is allowed only with sanitised HTML; each use carries an explicit disable comment.
      'vue/no-v-html': 'error',
      '@intlify/vue-i18n/no-raw-text': [
        'error',
        { ignorePattern: '^[-–—·:/+×%#()\\[\\]{}.,!?|0-9\\s]+$' },
      ],
      '@intlify/vue-i18n/no-missing-keys': 'error',
      '@intlify/vue-i18n/no-unused-keys': [
        'error',
        {
          extensions: ['.ts', '.vue'],
          src: './app',
          // Keys built at runtime (navigation table, difficulty, event state, instance codes,
          // toolbox registry, control error codes).
          ignores: [
            '/^nav\\./',
            '/^difficulty\\./',
            '/^labs\\.eventState\\./',
            '/^instance\\.(pending|errors)\\./',
            '/^toolbox\\.[a-zA-Z0-9]+\\.(title|description)$/',
            '/^control\\.errors\\./',
          ],
        },
      ],
      '@intlify/vue-i18n/no-v-html': 'error',
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_', varsIgnorePattern: '^_', caughtErrorsIgnorePattern: '^_' },
      ],
    },
  },
  {
    files: ['tests/**/*.ts', 'app/mock/**/*.ts'],
    rules: {
      '@typescript-eslint/no-explicit-any': 'off',
    },
  },
]
