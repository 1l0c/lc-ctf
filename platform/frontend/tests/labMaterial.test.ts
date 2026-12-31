// @vitest-environment jsdom
// The advisory body goes through DOMPurify, which needs jsdom (see sanitize.test.ts).
import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, RouterLink, type Router } from 'vue-router'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import type { Component } from 'vue'
import AdvisoryViewerTool from '~/components/toolbox/AdvisoryViewerTool.vue'
import CommitViewerTool from '~/components/toolbox/CommitViewerTool.vue'
import LabPage from '~/pages/labs/[slug].vue'
import type { Advisory, Commit } from '~/graphql/types'
import type { LabMaterialSummary } from '~/services/labs.service'
import { setServices } from '~/services'
import { useSession } from '~/composables/useSession'
import { toolPath } from '~/utils/toolbox/registry'
import { createTestI18n, fakeServices, flush, makeLab } from './helpers'

afterEach(() => {
  setServices(null)
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

async function mountAt(component: Component, path: string) {
  const router: Router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(component, {
    global: {
      plugins: [createVuetify({ components, directives }), createTestI18n(), router],
      stubs: { NuxtLink: RouterLink },
    },
  })
  await flush()
  await flush()
  return { wrapper, router }
}

const INDEX: LabMaterialSummary[] = [
  { slug: 'notes', number: 2, title: 'Notes', commitCount: 0, advisoryCount: 0 },
  { slug: 'remember-me', number: 21, title: 'Remember me', commitCount: 0, advisoryCount: 1 },
  { slug: 'helpdesk', number: 23, title: 'Helpdesk', commitCount: 2, advisoryCount: 2 },
  { slug: 'ledger', number: 24, title: 'Ledger', commitCount: 1, advisoryCount: 0 },
]

const COMMITS: Record<string, Commit[]> = {
  helpdesk: [
    {
      hash: '9f3c2ab41d0e5f6a7b8c9d0e1f2a3b4c5d6e7f80',
      author: 'Dana Reyes <dana@shop.test>',
      date: '2026-03-02T09:14:00+00:00',
      message: 'Load the signing key from settings\n\nNo more hard-coded key.',
      diff: '--- a/s.py\n+++ b/s.py\n@@ -1,2 +1,2 @@\n DEBUG = False\n-KEY = "dev"\n+KEY = env("KEY")',
    },
    {
      hash: '4e1d0c7',
      author: '<b>Mallory</b>',
      date: '2026-02-27T16:40:05+00:00',
      message: 'Log tokens <img src=x onerror=alert(1)>',
      diff: '+<script>alert(1)</script>',
    },
  ],
  ledger: [
    {
      hash: 'abcdef1',
      author: 'Lee <lee@ledger.test>',
      date: '2026-01-01T00:00:00+00:00',
      message: 'Initial import',
      diff: '+x = 1',
    },
  ],
}

const ADVISORIES: Record<string, Advisory[]> = {
  'remember-me': [
    {
      id: 'PYSEC-2026-0042',
      package: 'django-remember',
      severity: 'CRITICAL',
      affected: '<=0.9.1',
      fixed: '0.9.2',
      title: 'Constant signing key',
      published: '2026-01-15',
      body: 'Rotate the key.',
    },
  ],
  helpdesk: [
    {
      id: 'ACME-2026-0007',
      package: 'acme-auth',
      severity: 'HIGH',
      affected: '<1.4.2',
      fixed: '1.4.2',
      title: 'Bypass <img src=x onerror=alert(1)>',
      published: '2026-02-10',
      body: 'Skips the **signature** check. <script>alert(1)</script> <img src=x onerror=alert(2)>',
    },
    {
      id: 'ACME-2026-0011',
      package: 'acme-markdown',
      severity: 'LOW',
      affected: '>=2.0.0, <2.0.3',
      fixed: '2.0.3',
      title: 'Slow lists',
      published: '2026-03-01',
      body: 'Quadratic.',
    },
  ],
}

function install(overrides: Record<string, unknown> = {}) {
  const labs = {
    getLabMaterialIndex: vi.fn(async () => INDEX),
    getLabCommits: vi.fn(async (slug: string) => COMMITS[slug] ?? null),
    getLabAdvisories: vi.fn(async (slug: string) => ADVISORIES[slug] ?? null),
    ...overrides,
  }
  fakeServices({ labs })
  return labs
}

const hasHandler = (root: Element) =>
  [root, ...root.querySelectorAll('*')].some((el) =>
    [...el.attributes].some((a) => a.name.startsWith('on')),
  )

describe('CommitViewerTool', () => {
  it('preselects ?lab= and shows each commit with its diff', async () => {
    const labs = install()
    const { wrapper } = await mountAt(CommitViewerTool, '/toolbox/commit-viewer?lab=helpdesk')
    expect(labs.getLabCommits).toHaveBeenCalledWith('helpdesk')
    const commits = wrapper.findAll('[data-test="commit"]')
    expect(commits.map((c) => c.attributes('data-hash'))).toEqual([
      '9f3c2ab41d0e5f6a7b8c9d0e1f2a3b4c5d6e7f80',
      '4e1d0c7',
    ])
    const first = commits[0]!
    expect(first.get('[data-test="commit-hash"]').text()).toBe('9f3c2ab')
    expect(first.get('[data-test="commit-subject"]').text()).toBe(
      'Load the signing key from settings',
    )
    expect(first.get('[data-test="commit-body"]').text()).toBe('No more hard-coded key.')
    expect(first.get('[data-test="commit-author"]').text()).toBe('Dana Reyes <dana@shop.test>')
    expect(first.get('[data-test="commit-date"]').attributes('datetime')).toBe(
      '2026-03-02T09:14:00+00:00',
    )
    const rows = first.findAll('[data-test="diff-view"] tr')
    expect(rows.map((r) => r.attributes('data-type'))).toEqual([
      'meta',
      'meta',
      'hunk',
      'ctx',
      'del',
      'add',
    ])
  })

  it('renders hostile commit text as text', async () => {
    install()
    const { wrapper } = await mountAt(CommitViewerTool, '/toolbox/commit-viewer?lab=helpdesk')
    const hostile = wrapper.findAll('[data-test="commit"]')[1]!
    expect(hostile.text()).toContain('<img src=x onerror=alert(1)>')
    expect(hostile.text()).toContain('<b>Mallory</b>')
    expect(hostile.text()).toContain('<script>alert(1)</script>')
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.find('b').exists()).toBe(false)
    expect(hasHandler(wrapper.element)).toBe(false)
  })

  it('lists only labs with commits and defaults to the first, recording it in the URL', async () => {
    const labs = install()
    const { wrapper, router } = await mountAt(CommitViewerTool, '/toolbox/commit-viewer')
    expect(labs.getLabCommits).toHaveBeenCalledWith('helpdesk')
    await flush()
    expect(router.currentRoute.value.query.lab).toBe('helpdesk')
    const picker = wrapper.findComponent(components.VSelect)
    expect((picker.props('items') as { value: string }[]).map((i) => i.value)).toEqual([
      'helpdesk',
      'ledger',
    ])
    await picker.setValue('ledger')
    await flush()
    await flush()
    expect(labs.getLabCommits).toHaveBeenLastCalledWith('ledger')
    expect(wrapper.findAll('[data-test="commit"]')).toHaveLength(1)
    expect(router.currentRoute.value.query.lab).toBe('ledger')
  })

  it('follows a new ?lab= while open', async () => {
    const labs = install()
    const { wrapper, router } = await mountAt(CommitViewerTool, '/toolbox/commit-viewer?lab=ledger')
    await router.push('/toolbox/commit-viewer?lab=helpdesk')
    await flush()
    expect(labs.getLabCommits).toHaveBeenLastCalledWith('helpdesk')
    expect(wrapper.findAll('[data-test="commit"]')).toHaveLength(2)
  })

  it('explains an unknown or hidden ?lab= and falls back to the first lab', async () => {
    install()
    const { wrapper } = await mountAt(CommitViewerTool, '/toolbox/commit-viewer?lab=notes')
    expect(wrapper.get('[data-test="unknown-lab"]').text()).toContain('notes')
    expect(wrapper.findAll('[data-test="commit"]')).toHaveLength(2)
  })

  it('shows an empty state when no visible lab has commits', async () => {
    const labs = install({ getLabMaterialIndex: vi.fn(async () => [INDEX[0]]) })
    const { wrapper } = await mountAt(CommitViewerTool, '/toolbox/commit-viewer')
    expect(wrapper.get('[data-test="no-labs"]').text()).toContain('No commit history available')
    expect(labs.getLabCommits).not.toHaveBeenCalled()
  })

  it('offers a retry when the lab list fails to load', async () => {
    const getLabMaterialIndex = vi
      .fn()
      .mockRejectedValueOnce(new Error('down'))
      .mockResolvedValue(INDEX)
    install({ getLabMaterialIndex })
    const { wrapper } = await mountAt(CommitViewerTool, '/toolbox/commit-viewer')
    expect(wrapper.text()).toContain('could not be loaded')
    await wrapper.get('button').trigger('click')
    await flush()
    await flush()
    expect(wrapper.findAll('[data-test="commit"]')).toHaveLength(2)
  })
})

describe('AdvisoryViewerTool', () => {
  it('shows advisories with severity, package, versions and Markdown body', async () => {
    const labs = install()
    const { wrapper } = await mountAt(AdvisoryViewerTool, '/toolbox/advisory-viewer?lab=helpdesk')
    expect(labs.getLabAdvisories).toHaveBeenCalledWith('helpdesk')
    const items = wrapper.findAll('[data-test="advisory"]')
    expect(items.map((a) => a.attributes('data-id'))).toEqual(['ACME-2026-0007', 'ACME-2026-0011'])
    const first = items[0]!
    const pill = first.get('[data-test="severity-pill"]')
    expect(pill.text()).toBe('High')
    expect(pill.classes()).toContain('pill--orange')
    expect(items[1]!.get('[data-test="severity-pill"]').classes()).toContain('pill--sky')
    expect(first.get('[data-test="advisory-package"]').text()).toBe('acme-auth')
    expect(first.get('[data-test="advisory-affected"]').text()).toBe('<1.4.2')
    expect(first.get('[data-test="advisory-fixed"]').text()).toBe('1.4.2')
    expect(first.get('[data-test="advisory-published"]').text()).toBe('2026-02-10')
    expect(first.get('[data-test="markdown"] strong').text()).toBe('signature')
  })

  it('renders hostile advisory content safely', async () => {
    install()
    const { wrapper } = await mountAt(AdvisoryViewerTool, '/toolbox/advisory-viewer?lab=helpdesk')
    expect(wrapper.get('[data-test="advisory-title"]').text()).toBe(
      'Bypass <img src=x onerror=alert(1)>',
    )
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.find('img').exists()).toBe(false)
    expect(hasHandler(wrapper.element)).toBe(false)
  })

  it('lists labs with advisories and uses the critical colour', async () => {
    install()
    const { wrapper } = await mountAt(AdvisoryViewerTool, '/toolbox/advisory-viewer')
    const picker = wrapper.findComponent(components.VSelect)
    expect((picker.props('items') as { value: string }[]).map((i) => i.value)).toEqual([
      'remember-me',
      'helpdesk',
    ])
    const pill = wrapper.get('[data-test="severity-pill"]')
    expect(pill.text()).toBe('Critical')
    expect(pill.classes()).toContain('pill--red')
  })

  it('shows an empty state when no visible lab has advisories', async () => {
    install({ getLabMaterialIndex: vi.fn(async () => []) })
    const { wrapper } = await mountAt(AdvisoryViewerTool, '/toolbox/advisory-viewer')
    expect(wrapper.get('[data-test="no-labs"]').text()).toContain('No advisories available')
  })
})

describe('Lab page material links', () => {
  function mountLab(lab: ReturnType<typeof makeLab>) {
    fakeServices({
      labs: { getLab: vi.fn(async () => lab), getLabState: vi.fn(async () => lab) },
    })
    return mountAt(LabPage, `/labs/${lab.slug}`)
  }

  it('links to the viewers with the lab preselected when it has material', async () => {
    vi.stubGlobal('useRuntimeConfig', () => ({ public: { pollIntervalMs: 60000 } }))
    vi.stubGlobal('useHead', () => undefined)
    const lab = makeLab({
      slug: 'helpdesk',
      commits: COMMITS.helpdesk!,
      advisories: ADVISORIES.helpdesk!,
    })
    const { wrapper } = await mountLab(lab)
    expect(wrapper.get('[data-test="lab-commits-link"]').attributes('href')).toBe(
      toolPath('commit-viewer', { lab: 'helpdesk' }),
    )
    expect(wrapper.get('[data-test="lab-commits-link"]').text()).toContain('Commit history (2)')
    expect(wrapper.get('[data-test="lab-advisories-link"]').attributes('href')).toBe(
      '/toolbox/advisory-viewer?lab=helpdesk',
    )
    vi.unstubAllGlobals()
  })

  it.each([
    [true, false],
    [false, true],
  ])('staff %s without a team: start disabled is %s', async (isStaff, disabled) => {
    vi.stubGlobal('useRuntimeConfig', () => ({ public: { pollIntervalMs: 60000 } }))
    vi.stubGlobal('useHead', () => undefined)
    useSession().viewer.value = { isStaff, team: null }
    const { wrapper } = await mountLab(makeLab())
    expect(wrapper.find('[data-test="facilitator-testing"]').exists()).toBe(isStaff)
    const start = wrapper.get('[data-test="instance-start"]')
    expect(start.attributes('disabled') !== undefined).toBe(disabled)
    useSession().reset()
    vi.unstubAllGlobals()
  })

  it('shows no material section without commits or advisories', async () => {
    vi.stubGlobal('useRuntimeConfig', () => ({ public: { pollIntervalMs: 60000 } }))
    vi.stubGlobal('useHead', () => undefined)
    const { wrapper } = await mountLab(makeLab())
    expect(wrapper.find('[data-test="lab-description"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="lab-material"]').exists()).toBe(false)
    vi.unstubAllGlobals()
  })
})
