import { afterEach, describe, expect, it, vi } from 'vitest'
import AnswerTask from '~/components/lab/AnswerTask.vue'
import { setServices } from '~/services'
import { fakeServices, flush, makeLab, makeTask, mountWith } from './helpers'

function mountTask(task = makeTask(), submitAnswer = vi.fn()) {
  fakeServices({ labs: { submitAnswer } })
  return mountWith(AnswerTask, { props: { task, label: 'Question 1' } })
}

describe('AnswerTask', () => {
  afterEach(() => {
    setServices(null)
    vi.useRealTimers()
  })

  it('uses the answer mask as the placeholder, so the answer length is visible', () => {
    const masked = mountTask(makeTask({ answerMask: '*****' }))
    expect(masked.get('[data-test="answer-input"] input').attributes('placeholder')).toBe('*****')
    const plain = mountTask()
    expect(plain.get('[data-test="answer-input"] input').attributes('placeholder')).toBe(
      'Your answer',
    )
  })

  it('shows how many attempts are left and closes the question at zero', () => {
    const open = mountTask(makeTask({ attemptsLeft: 2 }))
    expect(open.get('[data-test="attempts-left"]').text()).toContain('2 attempts left')
    expect(open.find('[data-test="task-closed"]').exists()).toBe(false)
    expect(
      mountTask(makeTask({ attemptsLeft: 1 }))
        .get('[data-test="attempts-left"]')
        .text(),
    ).toContain('1 attempt left')

    const closed = mountTask(makeTask({ attemptsLeft: 0, canAttempt: false }))
    expect(closed.get('[data-test="task-closed"]').text()).toContain('No attempts left')
    // Visible on the collapsed row too.
    expect(closed.get('[data-test="task-closed-badge"]').text()).toContain('No attempts left')
    expect(open.find('[data-test="task-closed-badge"]').exists()).toBe(false)
    expect(closed.find('[data-test="answer-form"]').exists()).toBe(false)

    // The flag has no counter.
    const flag = mountTask(makeTask({ kind: 'FLAG', attemptsLeft: null }))
    expect(flag.find('[data-test="attempts-left"]').exists()).toBe(false)
    expect(flag.find('[data-test="answer-form"]').exists()).toBe(true)
  })

  it('keeps the box after the task is done, disabled, with the answer the team gave', () => {
    const done = mountTask(makeTask({ done: true, canAttempt: false, myAnswer: 'price' }))
    const box = done.get('[data-test="answer-given"] input')
    expect((box.element as HTMLInputElement).value).toBe('price')
    expect(box.attributes('disabled')).toBeDefined()
    expect(done.find('[data-test="answer-form"]').exists()).toBe(false)
    expect(done.find('[data-test="attempts-left"]').exists()).toBe(false)

    // Solved before answers were stored: the disabled box is still there, without a value.
    const old = mountTask(makeTask({ done: true, canAttempt: false, myAnswer: null }))
    const empty = old.get('[data-test="answer-given"] input')
    expect((empty.element as HTMLInputElement).value).toBe('')
    expect(empty.attributes('placeholder')).toBe('Answered')
  })

  it('shows the prompt and points, and under the box only the attempts left', () => {
    const wrapper = mountTask()
    expect(wrapper.text()).toContain('Which form field')
    expect(wrapper.find('[data-test="format-hint"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('A field name')
    expect(wrapper.get('[data-test="attempts-left"]').text()).toBe('3 attempts left')
    expect(wrapper.get('[data-test="attempts-left"]').find('.v-icon').exists()).toBe(false)
    expect(wrapper.get('[data-test="task-points"]').text()).toContain('20 pts')
  })

  it('submits the trimmed answer and reports success', async () => {
    const lab = makeLab()
    const submitAnswer = vi.fn().mockResolvedValue({
      ok: true,
      correct: true,
      pointsAwarded: 20,
      cooldownSeconds: 0,
      lab,
    })
    const wrapper = mountTask(makeTask(), submitAnswer)
    const submit = wrapper.get('[data-test="answer-submit"]')
    expect(submit.attributes('disabled')).toBeDefined()

    await wrapper.get('[data-test="answer-input"] input').setValue('  price  ')
    expect(submit.attributes('disabled')).toBeUndefined()
    await wrapper.get('[data-test="answer-form"]').trigger('submit')
    await flush()

    expect(submitAnswer).toHaveBeenCalledWith('price-tag:main:q0', 'price')
    expect(wrapper.get('[data-test="answer-feedback"]').text()).toContain('+20 pts')
    expect(wrapper.emitted('answered')?.[0]?.[0]).toMatchObject({ correct: true, lab })
  })

  it('shows the server message on a wrong answer', async () => {
    const submitAnswer = vi.fn().mockResolvedValue({
      ok: true,
      correct: false,
      message: 'Not correct.',
      cooldownSeconds: 0,
    })
    const wrapper = mountTask(makeTask(), submitAnswer)
    await wrapper.get('[data-test="answer-input"] input').setValue('amount')
    await wrapper.get('[data-test="answer-form"]').trigger('submit')
    await flush()
    const feedback = wrapper.get('[data-test="answer-feedback"]')
    expect(feedback.text()).toBe('Not correct.')
    expect(feedback.classes()).toContain('task__feedback--error')
  })

  it('shows the error message when the payload is not ok', async () => {
    const submitAnswer = vi.fn().mockResolvedValue({
      ok: false,
      error: 'event_not_running',
      message: 'The session is not running.',
    })
    const wrapper = mountTask(makeTask(), submitAnswer)
    await wrapper.get('[data-test="answer-input"] input').setValue('x')
    await wrapper.get('[data-test="answer-form"]').trigger('submit')
    await flush()
    expect(wrapper.get('[data-test="answer-feedback"]').text()).toBe('The session is not running.')
  })

  it('shows a network error when the request fails', async () => {
    const submitAnswer = vi.fn().mockRejectedValue(new Error('offline'))
    const wrapper = mountTask(makeTask(), submitAnswer)
    await wrapper.get('[data-test="answer-input"] input').setValue('x')
    await wrapper.get('[data-test="answer-form"]').trigger('submit')
    await flush()
    expect(wrapper.get('[data-test="answer-feedback"]').text()).toContain('Could not reach')
  })

  it('disables submission during the rate-limit cooldown and counts it down', async () => {
    vi.useFakeTimers()
    const submitAnswer = vi.fn().mockResolvedValue({
      ok: false,
      error: 'rate_limited',
      message: 'Too many wrong answers.',
      cooldownSeconds: 30,
    })
    const wrapper = mountTask(makeTask(), submitAnswer)
    await wrapper.get('[data-test="answer-input"] input').setValue('x')
    await wrapper.get('[data-test="answer-form"]').trigger('submit')
    await vi.advanceTimersByTimeAsync(0)

    expect(wrapper.get('[data-test="cooldown"]').text()).toContain('0:30')
    expect(wrapper.get('[data-test="answer-submit"]').attributes('disabled')).toBeDefined()

    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.get('[data-test="cooldown"]').text()).toContain('0:20')

    await vi.advanceTimersByTimeAsync(20_000)
    expect(wrapper.find('[data-test="cooldown"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="answer-submit"]').attributes('disabled')).toBeUndefined()

    // A second submit during cooldown is not sent.
    expect(submitAnswer).toHaveBeenCalledTimes(1)
  })

  it('starts in cooldown when the task reports one', () => {
    const wrapper = mountTask(makeTask({ cooldownSeconds: 12 }))
    expect(wrapper.get('[data-test="cooldown"]').text()).toContain('0:12')
  })

  it('hides the form once the task is done', () => {
    const wrapper = mountTask(makeTask({ done: true }))
    expect(wrapper.find('[data-test="answer-form"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="task-done"]').text()).toBe('Done')
  })

  it('renders a hostile prompt as text', () => {
    const wrapper = mountTask(makeTask({ prompt: '<img src=x onerror=alert(1)>' }))
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.text()).toContain('<img src=x onerror=alert(1)>')
  })
})

describe('AnswerTask flag defaults', () => {
  afterEach(() => setServices(null))

  it('falls back to a translated prompt for a flag task without text', () => {
    fakeServices({ labs: { submitAnswer: vi.fn() } })
    const wrapper = mountWith(AnswerTask, {
      props: { task: makeTask({ kind: 'FLAG', prompt: '', formatHint: null }), label: 'Flag' },
    })
    expect(wrapper.text()).toContain('Submit the flag you found')
    expect(wrapper.find('[data-test="format-hint"]').exists()).toBe(false)
  })
})
