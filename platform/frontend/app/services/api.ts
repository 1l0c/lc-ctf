import axios, { AxiosError, type AxiosAdapter, type AxiosInstance } from 'axios'

export const GRAPHQL_ENDPOINT = '/graphql'
export const CSRF_ENDPOINT = '/api/csrf/'

/** A failure the UI can show. `code` is 'network', 'http', 'graphql' or a payload error code. */
export class ApiError extends Error {
  constructor(
    message: string,
    public readonly code: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

type RetriableConfig = { _csrfRetried?: boolean }

/**
 * Axios instance for the platform API. The session cookie is HttpOnly and sent by the browser;
 * every POST carries the CSRF token fetched once from GET /api/csrf/.
 */
export function createApiClient(options: { adapter?: AxiosAdapter } = {}): AxiosInstance {
  const instance = axios.create({
    baseURL: '',
    withCredentials: true,
    timeout: 30000,
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    ...(options.adapter ? { adapter: options.adapter } : {}),
  })

  let csrfToken: Promise<string> | null = null
  const getCsrfToken = (): Promise<string> => {
    if (!csrfToken) {
      csrfToken = instance
        .get<{ csrfToken: string }>(CSRF_ENDPOINT)
        .then((res) => {
          const token = res.data?.csrfToken
          if (!token) throw new ApiError('Missing CSRF token', 'http')
          return token
        })
        .catch((err) => {
          csrfToken = null
          throw err
        })
    }
    return csrfToken
  }

  instance.interceptors.request.use(async (config) => {
    if ((config.method ?? 'get').toLowerCase() === 'post') {
      config.headers.set('X-CSRFToken', await getCsrfToken())
    }
    return config
  })

  // A 403 on a POST usually means the CSRF token rotated (for example after an admin login):
  // fetch a new one and retry once.
  instance.interceptors.response.use(undefined, async (error: AxiosError) => {
    const config = error.config as (typeof error.config & RetriableConfig) | undefined
    if (
      error.response?.status === 403 &&
      config &&
      (config.method ?? '').toLowerCase() === 'post' &&
      !config._csrfRetried
    ) {
      config._csrfRetried = true
      csrfToken = null
      return instance.request(config)
    }
    throw error
  })

  return instance
}

interface GraphqlResponse<T> {
  data?: T | null
  errors?: { message: string }[]
}

/**
 * Waits before each new try of a read that failed without an answer. A browser drops requests
 * in flight when its network changes for a moment (Wi-Fi roaming, a VPN, or a virtual network
 * interface such as a Docker network coming or going), and such changes come in bursts of
 * several seconds, so the tries are spread over about five seconds.
 */
export const READ_RETRY_DELAYS_MS = [300, 700, 1500, 3000]

// Errs on the side of "mutation": a document that is not retried is only less tolerant.
const isMutation = (query: string) => /(^|[\s}])mutation[\s({]/.test(query)
const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** True when the request got no answer at all and did not run into the timeout. */
function isDroppedRequest(error: AxiosError): boolean {
  return !error.response && error.code !== 'ECONNABORTED' && error.code !== 'ETIMEDOUT'
}

/**
 * Posts a gql-tag document and returns `data`, or throws an ApiError.
 *
 * A query that gets no answer is tried again after each of `retryDelaysMs`. A mutation is
 * never sent twice: the server may have run it even though the answer was lost.
 */
export async function gqlRequest<T>(
  $axios: AxiosInstance,
  query: string,
  variables?: Record<string, unknown>,
  options: { retryDelaysMs?: number[] } = {},
): Promise<T> {
  const delays = isMutation(query) ? [] : (options.retryDelaysMs ?? READ_RETRY_DELAYS_MS)
  let body: GraphqlResponse<T>
  for (let attempt = 0; ; attempt++) {
    try {
      const res = await $axios.post<GraphqlResponse<T>>(GRAPHQL_ENDPOINT, { query, variables })
      body = res.data
      break
    } catch (err) {
      const axiosError = err as AxiosError<GraphqlResponse<T>>
      if (axiosError.response?.data?.errors?.length) {
        throw new ApiError(axiosError.response.data.errors[0]!.message, 'graphql')
      }
      if (axiosError.response) {
        throw new ApiError(`HTTP ${axiosError.response.status}`, 'http')
      }
      if (attempt < delays.length && isDroppedRequest(axiosError)) {
        await wait(delays[attempt]!)
        continue
      }
      throw new ApiError(axiosError.message || 'Network error', 'network')
    }
  }
  if (!body?.data) {
    throw new ApiError(body?.errors?.[0]?.message ?? 'Empty response', 'graphql')
  }
  return body.data
}
