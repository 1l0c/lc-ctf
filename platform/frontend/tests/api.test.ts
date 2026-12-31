import { describe, expect, it, vi } from 'vitest'
import type { AxiosAdapter, InternalAxiosRequestConfig } from 'axios'
import { ApiError, createApiClient, gqlRequest } from '~/services/api'
import { createServices } from '~/services'

function adapter(
  handler: (config: InternalAxiosRequestConfig) => { status: number; data: unknown },
) {
  const calls: InternalAxiosRequestConfig[] = []
  const fn: AxiosAdapter = async (config) => {
    calls.push(config)
    const { status, data } = handler(config)
    const response = { data, status, statusText: '', headers: {}, config }
    if (status >= 400) {
      throw Object.assign(new Error(`status ${status}`), { isAxiosError: true, config, response })
    }
    return response
  }
  return { fn, calls }
}

describe('API client', () => {
  it('fetches the CSRF token once and sends it on every POST with credentials', async () => {
    const { fn, calls } = adapter((config) =>
      config.url === '/api/csrf/'
        ? { status: 200, data: { csrfToken: 'tok' } }
        : { status: 200, data: { data: { event: { state: 'RUNNING' } } } },
    )
    const client = createApiClient({ adapter: fn })
    const services = createServices(client)
    await services.event.getEvent()
    await services.event.getEvent()

    const csrf = calls.filter((c) => c.url === '/api/csrf/')
    const posts = calls.filter((c) => c.url === '/graphql')
    expect(csrf).toHaveLength(1)
    expect(posts).toHaveLength(2)
    for (const post of posts) {
      expect(post.headers.get('X-CSRFToken')).toBe('tok')
      expect(post.withCredentials).toBe(true)
      expect(JSON.parse(post.data).query).toContain('query Event')
    }
  })

  it('refetches the token and retries once after a 403', async () => {
    let token = 0
    let posts = 0
    const { fn, calls } = adapter((config) => {
      if (config.url === '/api/csrf/') return { status: 200, data: { csrfToken: `tok${++token}` } }
      posts++
      return posts === 1
        ? { status: 403, data: { detail: 'CSRF' } }
        : { status: 200, data: { data: { viewer: { isStaff: false, team: null } } } }
    })
    const services = createServices(createApiClient({ adapter: fn }))
    const viewer = await services.team.getViewer()
    expect(viewer.isStaff).toBe(false)
    const graphql = calls.filter((c) => c.url === '/graphql')
    expect(graphql.map((c) => c.headers.get('X-CSRFToken'))).toEqual(['tok1', 'tok2'])
  })

  it('maps GraphQL errors and network failures to ApiError', async () => {
    const gqlError = adapter((config) =>
      config.url === '/api/csrf/'
        ? { status: 200, data: { csrfToken: 't' } }
        : { status: 200, data: { data: null, errors: [{ message: 'Query too deep' }] } },
    )
    await expect(
      gqlRequest(createApiClient({ adapter: gqlError.fn }), 'query X { a }'),
    ).rejects.toMatchObject({ code: 'graphql', message: 'Query too deep' })

    const offline: AxiosAdapter = vi.fn(async () => {
      throw Object.assign(new Error('Network Error'), { isAxiosError: true })
    })
    const err = await gqlRequest(
      createApiClient({ adapter: offline }),
      'query X { a }',
      undefined,
      { retryDelaysMs: [0, 0] },
    ).catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.code).toBe('network')
  })

  it('tries a query again when the request is dropped, and then answers', async () => {
    let posts = 0
    const flaky: AxiosAdapter = vi.fn(async (config) => {
      if (config.url === '/api/csrf/') {
        return { data: { csrfToken: 't' }, status: 200, statusText: '', headers: {}, config }
      }
      posts++
      if (posts < 3) {
        throw Object.assign(new Error('Network Error'), { isAxiosError: true, code: 'ERR_NETWORK' })
      }
      return { data: { data: { a: 1 } }, status: 200, statusText: '', headers: {}, config }
    })
    const data = await gqlRequest(createApiClient({ adapter: flaky }), 'query X { a }', undefined, {
      retryDelaysMs: [0, 0],
    })
    expect(data).toEqual({ a: 1 })
    expect(posts).toBe(3)
  })

  it('never sends a mutation twice, and does not retry a timeout or an HTTP error', async () => {
    const failing = (error: object) => {
      let posts = 0
      const fn: AxiosAdapter = async (config) => {
        if (config.url === '/api/csrf/') {
          return { data: { csrfToken: 't' }, status: 200, statusText: '', headers: {}, config }
        }
        posts++
        throw Object.assign(new Error('failed'), { isAxiosError: true, config, ...error })
      }
      return { fn, posts: () => posts }
    }
    const retry = { retryDelaysMs: [0, 0] }

    const dropped = failing({ code: 'ERR_NETWORK' })
    await expect(
      gqlRequest(
        createApiClient({ adapter: dropped.fn }),
        '\n  mutation M { a }',
        undefined,
        retry,
      ),
    ).rejects.toMatchObject({ code: 'network' })
    expect(dropped.posts()).toBe(1)

    const timedOut = failing({ code: 'ECONNABORTED' })
    await expect(
      gqlRequest(createApiClient({ adapter: timedOut.fn }), 'query X { a }', undefined, retry),
    ).rejects.toMatchObject({ code: 'network' })
    expect(timedOut.posts()).toBe(1)

    const serverError = failing({ response: { status: 502, data: 'Bad Gateway' } })
    await expect(
      gqlRequest(createApiClient({ adapter: serverError.fn }), 'query X { a }', undefined, retry),
    ).rejects.toMatchObject({ code: 'http' })
    expect(serverError.posts()).toBe(1)
  })

  it('passes mutation variables through', async () => {
    const { fn, calls } = adapter((config) =>
      config.url === '/api/csrf/'
        ? { status: 200, data: { csrfToken: 't' } }
        : { status: 200, data: { data: { submitAnswer: { ok: true, correct: true } } } },
    )
    const services = createServices(createApiClient({ adapter: fn }))
    const payload = await services.labs.submitAnswer('42', 'price')
    expect(payload.correct).toBe(true)
    const body = JSON.parse(calls.at(-1)!.data)
    expect(body.variables).toEqual({ taskId: '42', answer: 'price' })
    expect(body.query).toContain('mutation SubmitAnswer')
  })
})
