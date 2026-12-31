import { afterEach, describe, expect, it, vi } from 'vitest'
import FixTask from '~/components/lab/FixTask.vue'
import { setServices } from '~/services'
import type { FixOption } from '~/graphql/types'
import { fakeServices, flush, makeTask, mountWith } from './helpers'

const DIFF = `--- a/shop/views.py
+++ b/shop/views.py
@@ -12,3 +12,3 @@
 def buy(request):
-    price = int(request.POST["price"])
+    price = product.price`

function options(answered = false, chosenIndex = 1): FixOption[] {
  return [0, 1, 2, 3].map((i) => ({
    id: `opt-${i}`,
    diff: DIFF,
    why: answered ? `why ${i}` : null,
    correct: answered ? i === 0 : null,
    chosen: answered && i === chosenIndex,
  }))
}

const fixTask = (overrides = {}) =>
  makeTask({
    id: 'fix-1',
    kind: 'FIX',
    prompt: 'Which change fixes the bug?',
    formatHint: null,
    points: 150,
    ...overrides,
  })

describe('FixTask', () => {
  afterEach(() => {
    setServices(null)
    document.body.innerHTML = ''
  })

  it('is locked until the flag is captured', () => {
    fakeServices({ labs: { submitFix: vi.fn() } })
    const wrapper = mountWith(FixTask, {
      props: { task: fixTask({ locked: true, options: null }), label: 'Fix' },
    })
    expect(wrapper.get('[data-test="fix-task"]').attributes('data-state')).toBe('locked')
    expect(wrapper.get('[data-test="fix-locked"]').text()).toContain('Capture')
    expect(wrapper.findAll('[data-test="fix-option"]')).toHaveLength(0)
  })

  it('shows four diffs, the one-attempt warning, and confirms before submitting', async () => {
    const submitFix = vi.fn().mockResolvedValue({ ok: true, correct: false })
    fakeServices({ labs: { submitFix } })
    const wrapper = mountWith(FixTask, {
      props: { task: fixTask({ options: options() }), label: 'Fix' },
      attachTo: document.body,
    })

    expect(wrapper.findAll('[data-test="fix-option"]')).toHaveLength(4)
    expect(wrapper.findAll('[data-test="diff-view"]')).toHaveLength(4)
    expect(wrapper.get('[data-test="fix-warning"]').text()).toContain('One attempt')

    const submit = wrapper.get('[data-test="fix-submit"]')
    expect(submit.attributes('disabled')).toBeDefined()

    await wrapper.findAll('input[type="radio"]')[2]!.setValue(true)
    expect(submit.attributes('disabled')).toBeUndefined()

    await submit.trigger('click')
    await flush()
    const dialog = document.body.querySelector('[data-test="confirm-dialog"]')
    expect(dialog?.textContent).toContain('option C')
    expect(submitFix).not.toHaveBeenCalled()

    // Cancel does not submit.
    ;(document.body.querySelector('[data-test="confirm-cancel"]') as HTMLElement).click()
    await flush()
    expect(submitFix).not.toHaveBeenCalled()

    await submit.trigger('click')
    await flush()
    ;(document.body.querySelector('[data-test="confirm-ok"]') as HTMLElement).click()
    await flush()
    expect(submitFix).toHaveBeenCalledWith('fix-1', 'opt-2')
    expect(wrapper.emitted('answered')).toHaveLength(1)
    wrapper.unmount()
  })

  it('surfaces the server message when the attempt is rejected', async () => {
    const submitFix = vi
      .fn()
      .mockResolvedValue({ ok: false, error: 'no_attempts_left', message: 'Already answered.' })
    fakeServices({ labs: { submitFix } })
    const wrapper = mountWith(FixTask, {
      props: { task: fixTask({ options: options() }), label: 'Fix' },
      attachTo: document.body,
    })
    await wrapper.findAll('input[type="radio"]')[0]!.setValue(true)
    await wrapper.get('[data-test="fix-submit"]').trigger('click')
    await flush()
    ;(document.body.querySelector('[data-test="confirm-ok"]') as HTMLElement).click()
    await flush()
    expect(wrapper.get('[data-test="fix-error"]').text()).toBe('Already answered.')
    wrapper.unmount()
  })

  it('after a wrong answer shows the explanation, the correct option, the choice and every why', () => {
    fakeServices({ labs: { submitFix: vi.fn() } })
    const wrapper = mountWith(FixTask, {
      props: {
        task: fixTask({
          options: options(true, 1),
          canAttempt: false,
          done: false,
          explanation: 'The price must come from the server.',
        }),
        label: 'Fix',
      },
    })
    expect(wrapper.get('[data-test="fix-task"]').attributes('data-state')).toBe('answered')
    expect(wrapper.find('[data-test="fix-submit"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="fix-result"]').attributes('data-correct')).toBe('false')
    expect(wrapper.get('[data-test="fix-explanation"]').text()).toContain('from the server')

    const results = wrapper.findAll('[data-test="fix-option-result"]')
    expect(results).toHaveLength(4)
    expect(results[0]!.find('[data-test="fix-correct-badge"]').exists()).toBe(true)
    expect(results[1]!.find('[data-test="fix-chosen-badge"]').exists()).toBe(true)
    expect(results[1]!.classes()).toContain('fix-option--chosen-wrong')
    expect(wrapper.findAll('[data-test="fix-why"]').map((w) => w.text())).toEqual([
      'why 0',
      'why 1',
      'why 2',
      'why 3',
    ])
  })

  it('renders the explanation and every why through MarkdownView, not as pre-wrapped text', () => {
    fakeServices({ labs: { submitFix: vi.fn() } })
    const wrapper = mountWith(FixTask, {
      props: {
        task: fixTask({
          options: options(true, 0),
          canAttempt: false,
          explanation: 'Compute the total from\n`product.price`.',
        }),
        label: 'Fix',
      },
    })
    // The Markdown output itself is checked in jsdom (sanitize.test.ts).
    const explanation = wrapper.get('[data-test="fix-explanation"]')
    expect(explanation.find('[data-test="markdown"]').exists()).toBe(true)
    expect(explanation.classes()).not.toContain('prewrap')
    for (const why of wrapper.findAll('[data-test="fix-why"]')) {
      expect(why.find('[data-test="markdown"]').exists()).toBe(true)
    }
  })

  it('after a correct answer shows success', () => {
    fakeServices({ labs: { submitFix: vi.fn() } })
    const wrapper = mountWith(FixTask, {
      props: {
        task: fixTask({ options: options(true, 0), canAttempt: false, done: true }),
        label: 'Fix',
      },
    })
    expect(wrapper.get('[data-test="fix-result"]').attributes('data-correct')).toBe('true')
  })

  it('renders diff lines with add and remove classes, as text', () => {
    fakeServices({ labs: { submitFix: vi.fn() } })
    const hostile = `@@ -1 +1 @@\n-<script>alert(1)</script>\n+<b>ok</b>`
    const opts = options().map((o) => ({ ...o, diff: hostile }))
    const wrapper = mountWith(FixTask, {
      props: { task: fixTask({ options: opts }), label: 'Fix' },
    })
    const diff = wrapper.get('[data-test="diff-view"]')
    expect(diff.find('script').exists()).toBe(false)
    expect(diff.find('b').exists()).toBe(false)
    expect(diff.find('.diff-line--del').text()).toContain('<script>alert(1)</script>')
    expect(diff.find('.diff-line--add').text()).toContain('<b>ok</b>')
    expect(diff.find('.diff-line--hunk').exists()).toBe(true)
  })
})
