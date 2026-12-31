import type { AxiosAdapter } from 'axios'
import { createServices, setServices } from '~/services'
import { createApiClient } from '~/services/api'

// Nuxt parses NUXT_PUBLIC_MOCK_API=1 as the number 1.
const isOn = (value: unknown) => ['1', 'true'].includes(String(value).toLowerCase())

export default defineNuxtPlugin({
  name: 'ctf-api',
  async setup() {
    let adapter: AxiosAdapter | undefined
    // The mock API exists only in `nuxi dev` with NUXT_PUBLIC_MOCK_API=1. `import.meta.dev` is
    // false in `nuxi build`/`nuxi generate`, so this branch and the mock module are dropped there.
    if (import.meta.dev && isOn(useRuntimeConfig().public.mockApi)) {
      const { createMockAdapter } = await import('~/mock/adapter')
      adapter = createMockAdapter()
      console.info('[ctf] Mock API enabled (NUXT_PUBLIC_MOCK_API=1)')
    }
    setServices(createServices(createApiClient({ adapter })))
  },
})
