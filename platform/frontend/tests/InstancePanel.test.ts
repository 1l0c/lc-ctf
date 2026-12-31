import { afterEach, describe, expect, it, vi } from 'vitest'
import InstancePanel from '~/components/lab/InstancePanel.vue'
import { setServices } from '~/services'
import type { Instance } from '~/graphql/types'
import { fakeServices, flush, mountWith } from './helpers'

function mountPanel(instance: Instance, run = vi.fn()) {
  fakeServices({ instances: { run } })
  return mountWith(InstancePanel, {
    props: { labSlug: 'price-tag', instance, lifetimeMinutes: 15 },
  })
}

describe('InstancePanel', () => {
  afterEach(() => {
    setServices(null)
    // Dialogs are teleported to the body and outlive their wrapper.
    document.body.innerHTML = ''
  })

  it('offers Start when stopped', () => {
    const wrapper = mountPanel({ state: 'STOPPED' })
    expect(wrapper.get('[data-test="instance-panel"]').attributes('data-status')).toBe('stopped')
    expect(wrapper.text()).toContain('Start your own copy of this lab.')
    expect(wrapper.find('[data-test="instance-start"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="instance-stop"]').exists()).toBe(false)
  })

  it('shows the URL as a new-tab link, the countdown and the actions when running', () => {
    const wrapper = mountPanel({
      state: 'RUNNING',
      url: 'http://127.0.0.1:20017',
      remainingSeconds: 754,
    })
    const link = wrapper.get('[data-test="instance-url"] a')
    expect(link.attributes('href')).toBe('http://127.0.0.1:20017/')
    expect(link.attributes('target')).toBe('_blank')
    expect(link.attributes('rel')).toContain('noopener')
    expect(wrapper.get('[data-test="instance-countdown"]').text()).toContain('12:34')
    for (const action of ['extend', 'restart', 'stop']) {
      expect(wrapper.get(`[data-test="instance-${action}"]`).attributes('disabled')).toBeUndefined()
    }
  })

  it('never renders a non-http URL', () => {
    const wrapper = mountPanel({
      state: 'RUNNING',
      url: 'javascript:alert(1)',
      remainingSeconds: 600,
    })
    expect(wrapper.find('[data-test="instance-url"]').exists()).toBe(false)
  })

  it('shows a progress state while starting', () => {
    const wrapper = mountPanel({ state: 'STARTING', remainingSeconds: 900 })
    expect(wrapper.find('[data-test="instance-starting"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="instance-status"]').text()).toBe('Starting')
  })

  it('shows the server message on errors, and disables Restart during its cooldown', async () => {
    const run = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        instance: { state: 'RUNNING', url: 'http://127.0.0.1:20018', remainingSeconds: 900 },
      })
      .mockResolvedValueOnce({ ok: false, error: 'spawner_error', message: 'Docker is down.' })
    const wrapper = mountPanel(
      { state: 'RUNNING', url: 'http://127.0.0.1:20017', remainingSeconds: 600 },
      run,
    )
    await wrapper.get('[data-test="instance-restart"]').trigger('click')
    await flush()
    const restart = wrapper.get('[data-test="instance-restart"]')
    expect(restart.attributes('disabled')).toBeDefined()
    expect(restart.text()).toMatch(/Restart \(\d+s\)/)
    expect(wrapper.emitted('changed')).toHaveLength(1)

    await wrapper.get('[data-test="instance-extend"]').trigger('click')
    await flush()
    expect(wrapper.get('[data-test="instance-error"]').text()).toContain('Docker is down.')
  })

  it('at the limit, lets the team pick which running instance to stop', async () => {
    const limit = {
      ok: false,
      error: 'instance_limit',
      instance: null,
      running: [
        { labSlug: 'notes', labTitle: 'Notes' },
        { labSlug: 'search', labTitle: 'Search' },
      ],
    }
    const run = vi
      .fn()
      .mockResolvedValueOnce(limit)
      .mockResolvedValueOnce({ ok: true, instance: { state: 'STOPPED' } })
      .mockResolvedValueOnce({
        ok: true,
        instance: { state: 'RUNNING', url: 'http://127.0.0.1:20017', remainingSeconds: 900 },
      })
    const wrapper = mountPanel({ state: 'STOPPED' }, run)
    await wrapper.get('[data-test="instance-start"]').trigger('click')
    await flush()

    const options = () =>
      [...document.body.querySelectorAll('[data-test="limit-option"]')] as HTMLElement[]
    expect(options().map((o) => o.textContent?.trim())).toEqual(['NotesStop', 'Search'])
    // The most recently started instance is preselected.
    expect(options().map((o) => o.getAttribute('aria-checked'))).toEqual(['true', 'false'])

    options()[1]!.click()
    await flush()
    expect(options().map((o) => o.getAttribute('aria-checked'))).toEqual(['false', 'true'])
    ;(document.body.querySelector('[data-test="confirm-ok"]') as HTMLElement).click()
    await flush()
    await flush()
    expect(run.mock.calls.map((c) => c.slice(0, 2))).toEqual([
      ['start', 'price-tag'],
      ['stop', 'search'],
      ['start', 'price-tag'],
    ])
    wrapper.unmount()
  })

  it('at a limit of one, shows the single instance without a choice', async () => {
    const run = vi.fn().mockResolvedValueOnce({
      ok: false,
      error: 'instance_limit',
      instance: null,
      running: [{ labSlug: 'notes', labTitle: 'Notes' }],
    })
    const wrapper = mountPanel({ state: 'STOPPED' }, run)
    await wrapper.get('[data-test="instance-start"]').trigger('click')
    await flush()
    expect(document.body.querySelector('[data-test="limit-option"]')).toBeNull()
    expect(document.body.querySelector('[data-test="limit-stop"]')?.textContent).toContain('Notes')
    wrapper.unmount()
  })

  it('falls back to a translated message when the payload has none', async () => {
    const run = vi.fn().mockResolvedValue({ ok: false, error: 'instance_limit', message: null })
    const wrapper = mountPanel({ state: 'STOPPED' }, run)
    await wrapper.get('[data-test="instance-start"]').trigger('click')
    await flush()
    expect(wrapper.get('[data-test="instance-error"]').text()).toContain(
      'Stop one instance to start another',
    )
  })
})
