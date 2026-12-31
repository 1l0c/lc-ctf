import { describe, expect, it } from 'vitest'
import SolutionCard from '~/components/lab/SolutionCard.vue'
import { mountWith } from './helpers'

const lab = {
  format: 'GUIDED' as const,
  solution:
    '**What is trusted.** The price from the form.\n\n**Exploit.** Change the hidden `price` field to 0 and buy the flag.\n\n**Fix.** Look the price up on the server.',
  takeaway: '- Never trust what the browser sends.',
  solutionAnswers: [
    { stageTitle: 'Buy the flag', prompt: 'Which view handles the form?', answer: 'buy' },
    { stageTitle: 'Buy the flag', prompt: 'Which field is the price?', answer: '<b>price</b>' },
  ],
  solutionFixes: [
    {
      stageTitle: 'Buy the flag',
      prompt: 'Which change fixes the bug?',
      diff: '--- a/shop/views.py\n+++ b/shop/views.py\n@@ -1 +1 @@\n-price = form.price\n+price = product.price\n',
      why: 'The price is looked up on the server.',
      explanation: 'Client input is never a price.',
    },
  ],
}

describe('SolutionCard', () => {
  it('shows the four sections in order: questions, exploit, fix, take away', () => {
    const wrapper = mountWith(SolutionCard, { props: { lab } })
    const order = ['solution-questions', 'solution-exploit', 'solution-fix', 'lab-takeaway']
    const html = wrapper.html()
    const positions = order.map((name) => html.indexOf(`data-test="${name}"`))
    expect(positions.every((p) => p >= 0)).toBe(true)
    expect([...positions].sort((a, b) => a - b)).toEqual(positions)

    const answers = wrapper.findAll('[data-test="solution-answer"]')
    expect(answers.map((a) => a.get('.solution__answer').text())).toEqual(['buy', '<b>price</b>'])
    expect(answers[0]!.text()).toContain('Which view handles the form?')
    const exploit = wrapper.get('[data-test="solution-exploit"]').text()
    expect(exploit).toContain('hidden price field')
    // Only the exploit: no analysis and no fix paragraph in this section.
    expect(exploit).not.toContain('What is trusted')
    expect(exploit).not.toContain('Look the price up')
    expect(wrapper.get('[data-test="solution-fix-text"]').text()).toBe(
      'Look the price up on the server.',
    )
    expect(wrapper.get('[data-test="solution-fix"]').text()).toContain('looked up on the server')
    expect(wrapper.get('[data-test="lab-takeaway"]').text()).toContain('Never trust')
    // Answers are text, never markup.
    expect(wrapper.find('.solution__answer b').exists()).toBe(false)
  })

  it('leaves out the sections a lab does not have, and names the stage in a chain', () => {
    const chain = {
      format: 'CHAINED' as const,
      solution: 'Stage by stage.',
      takeaway: null,
      solutionAnswers: [],
      solutionFixes: [{ ...lab.solutionFixes[0]!, stageTitle: 'Read the log' }],
    }
    const wrapper = mountWith(SolutionCard, { props: { lab: chain } })
    expect(wrapper.find('[data-test="solution-questions"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="lab-takeaway"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="solution-fix-item"]').text()).toContain('Read the log:')
  })
})
