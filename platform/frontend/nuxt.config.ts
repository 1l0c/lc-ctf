// Nuxt config for the CTF platform frontend (static SPA, served by nginx in production).
const BACKEND = process.env.CTF_DEV_BACKEND || 'http://127.0.0.1:8000'
const MOCK_API = process.env.NUXT_PUBLIC_MOCK_API === '1'

// In dev, forward API calls to the Django dev server unless the mock API is on.
// The Host header is kept (no changeOrigin) so Django's Origin check for CSRF passes.
const devProxy = MOCK_API
  ? {}
  : {
      '/graphql': { target: `${BACKEND}/graphql`, changeOrigin: false },
      '/api': { target: `${BACKEND}/api`, changeOrigin: false },
      '/admin': { target: `${BACKEND}/admin`, changeOrigin: false },
      '/static/admin': { target: `${BACKEND}/static/admin`, changeOrigin: false },
    }

export default defineNuxtConfig({
  ssr: false,

  compatibilityDate: '2025-07-15',

  devtools: { enabled: false },

  telemetry: false,

  app: {
    head: {
      title: 'L&C CTF',
      htmlAttrs: { lang: 'en' },
      meta: [
        { charset: 'utf-8' },
        { name: 'viewport', content: 'width=device-width, initial-scale=1' },
        { name: 'referrer', content: 'same-origin' },
      ],
      link: [{ rel: 'icon', type: 'image/svg+xml', href: '/favicon.svg' }],
    },
  },

  css: [
    '@fontsource/quicksand/400.css',
    '@fontsource/quicksand/500.css',
    '@fontsource/quicksand/600.css',
    '@fontsource/quicksand/700.css',
    '@fontsource/fira-code/400.css',
    '@fontsource/fira-code/500.css',
    '~/assets/styles/main.scss',
  ],

  modules: ['vuetify-nuxt-module', '@nuxtjs/i18n'],

  i18n: {
    locales: [{ code: 'en', language: 'en-US', file: 'en.ts', name: 'English' }],
    defaultLocale: 'en',
    langDir: 'locales',
    strategy: 'no_prefix',
    detectBrowserLanguage: false,
    vueI18n: './i18n.config.ts',
    bundle: { optimizeTranslationDirective: false },
  },

  vuetify: {
    moduleOptions: {
      styles: { configFile: 'assets/styles/settings.scss' },
      // Vuetify's useLayout collides with Nuxt's; import Vuetify composables explicitly instead.
      importComposables: false,
    },
    vuetifyOptions: {
      icons: { defaultSet: 'mdi' },
      theme: {
        defaultTheme: 'light',
        themes: {
          light: {
            dark: false,
            colors: {
              primary: '#0081ba',
              accent: '#0081ba',
              secondary: '#334155',
              success: '#059669',
              info: '#0284c7',
              warning: '#d97706',
              error: '#dc2626',
              background: '#f8fafc',
              surface: '#ffffff',
              'on-background': '#0f172a',
              'on-surface': '#0f172a',
            },
          },
        },
      },
      defaults: {
        VBtn: { rounded: 'lg', class: 'text-none' },
        VCard: { rounded: 'lg', elevation: 0 },
        VTextField: { variant: 'outlined', density: 'compact', color: 'accent' },
        VAlert: { variant: 'tonal', density: 'compact' },
      },
    },
  },

  runtimeConfig: {
    public: {
      // Dev-only mock GraphQL API (NUXT_PUBLIC_MOCK_API=1). Ignored in production builds.
      mockApi: false,
      // Poll interval for the event and the current page, in milliseconds.
      pollIntervalMs: 5000,
    },
  },

  nitro: {
    devProxy,
  },

  hooks: {
    // vuetify-nuxt-module links .nuxt/vuetify.settings.scss but keeps it virtual, which 404s in
    // dev. Writing the template to disk fixes the dev server; builds are unaffected.
    'app:templates'(app) {
      for (const template of app.templates) {
        if (template.filename === 'vuetify.settings.scss') template.write = true
      }
    },
  },

  vite: {
    build: {
      sourcemap: false,
      // One script for the whole app. A page then never fetches more code after it has loaded,
      // so a dropped request can no longer break moving between pages.
      rolldownOptions: {
        output: { codeSplitting: false },
      },
    },
  },

  typescript: {
    typeCheck: false,
  },
})
