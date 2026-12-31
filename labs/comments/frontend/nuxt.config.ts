// Nuxt config for the Comments thread (static SPA, same stack as the platform frontend).
// The built files are served by the Django app, which also serves the JSON API, so the SPA
// talks to the API with same-origin relative paths.
export default defineNuxtConfig({
  ssr: false,

  compatibilityDate: '2025-07-15',

  devtools: { enabled: false },

  telemetry: false,

  app: {
    baseURL: '/',
    head: {
      title: 'Team discussion',
      htmlAttrs: { lang: 'en' },
      meta: [
        { charset: 'utf-8' },
        { name: 'viewport', content: 'width=device-width, initial-scale=1' },
        { name: 'referrer', content: 'same-origin' },
      ],
    },
  },
})
