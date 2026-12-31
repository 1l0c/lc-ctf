import { afterEach, describe, expect, it, vi } from 'vitest'
import OpenSolution from '~/components/lab/OpenSolution.vue'
import { fakeServices, flush, mountWith } from './helpers'

const dialog = () => document.querySelector('[data-test="confirm-dialog"]')
const click = async (selector: string) => {
  document.querySelector<HTMLElement>(selector)!.click()
  await flush()
}

function setup(teamPoints: number, payload: object = { ok: true, error: null, message: null }) {
  const openSolution = vi.fn().mockResolvedValue(payload)
  fakeServices({ labs: { openSolution } })
  const opened = vi.fn()
  const wrapper = mountWith(OpenSolution, {
    props: { lab: { slug: 'price-tag', teamPoints }, onOpened: opened },
    attachTo: document.body,
  })
  return { wrapper, openSolution, opened }
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('OpenSolution', () => {
  it('warns that no more points can be earned, and opens only after the confirmation', async () => {
    const { wrapper, openSolution, opened } = setup(60)
    await wrapper.get('[data-test="open-solution-button"]').trigger('click')
    await flush()
    expect(dialog()?.textContent).toContain("Your team can't earn any more points on this lab.")
    expect(dialog()?.textContent).toContain('You keep the 60 points you already have.')
    expect(dialog()?.textContent).toContain('This cannot be undone.')
    await click('[data-test="confirm-cancel"]')
    expect(openSolution).not.toHaveBeenCalled()

    await wrapper.get('[data-test="open-solution-button"]').trigger('click')
    await flush()
    await click('[data-test="confirm-ok"]')
    expect(openSolution).toHaveBeenCalledWith('price-tag')
    expect(opened).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('does not mention points to keep when there are none, and shows a refusal', async () => {
    const { wrapper, opened } = setup(0, {
      ok: false,
      error: 'solutions_off',
      message: 'The facilitator has not allowed teams to open solutions.',
    })
    await wrapper.get('[data-test="open-solution-button"]').trigger('click')
    await flush()
    expect(dialog()?.textContent).not.toContain('You keep')
    await click('[data-test="confirm-ok"]')
    expect(opened).not.toHaveBeenCalled()
    expect(wrapper.get('[data-test="open-solution-error"]').text()).toContain('not allowed')
    wrapper.unmount()
  })
})
