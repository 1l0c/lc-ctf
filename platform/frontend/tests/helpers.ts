import { mount, type ComponentMountingOptions } from '@vue/test-utils'
import { defineComponent, h, type Component } from 'vue'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import { VApp } from 'vuetify/components'
import en from '~~/i18n/messages/en.json'
import { setServices, type Services } from '~/services'
import type { Lab, Stage, Task } from '~/graphql/types'

export function createTestI18n() {
  return createI18n({ legacy: false, locale: 'en', fallbackLocale: 'en', messages: { en } })
}

export function createTestRouter(path = '/') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  void router.push(path)
  return router
}

export function plugins() {
  return [createVuetify({ components, directives }), createTestI18n(), createTestRouter()]
}

/** Mounts a component with Vuetify, i18n and a memory router. */
export function mountWith<T extends Component>(
  component: T,
  options: ComponentMountingOptions<T> & { layout?: boolean } = {} as any,
) {
  const { layout, ...rest } = options as any
  const global = {
    ...(rest.global ?? {}),
    plugins: [...plugins(), ...(rest.global?.plugins ?? [])],
  }
  if (!layout) return mount(component, { ...rest, global })
  // Layout components (app bar, drawer) need a v-app around them.
  const Wrapper = defineComponent({
    setup(_, { attrs }) {
      return () => h(VApp, null, { default: () => h(component as any, attrs) })
    },
  })
  return mount(Wrapper, { ...rest, attrs: rest.props, props: undefined, global })
}

/** Installs fake services; unspecified methods throw. */
export function fakeServices(partial: {
  [K in keyof Services]?: Partial<Record<keyof Services[K], unknown>>
}): Services {
  const services = partial as unknown as Services
  setServices(services)
  return services
}

export const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

export function makeTask(overrides: Partial<Task> = {}): Task {
  return {
    id: 'price-tag:main:q0',
    kind: 'QUESTION',
    prompt: 'Which form field does the server read the price from?',
    formatHint: 'A field name',
    points: 20,
    done: false,
    locked: false,
    options: null,
    canAttempt: true,
    cooldownSeconds: 0,
    attemptsLeft: 3,
    myAnswer: null,
    explanation: null,
    answerMask: null,
    hasHint: false,
    hintTaken: false,
    hint: null,
    hintCost: 10,
    ...overrides,
  }
}

export function makeStage(overrides: Partial<Stage> = {}): Stage {
  return {
    key: 'main',
    title: 'Buy the flag',
    value: 489,
    solves: 1,
    solvers: [],
    flagCaptured: false,
    hintTaken: false,
    hint: null,
    hintCost: 10,
    tasks: [makeTask()],
    ...overrides,
  }
}

export function makeLab(overrides: Partial<Lab> = {}): Lab {
  return {
    slug: 'price-tag',
    number: 1,
    title: 'Price tag',
    category: 'Design and error handling',
    tag: 'Trusting client input',
    difficulty: 'easy',
    format: 'GUIDED',
    enabled: true,
    lifetimeMinutes: 15,
    description: 'Buy the **flag**.',
    sourceFiles: [],
    solution: null,
    canOpenSolution: false,
    solutionOpened: false,
    teamPoints: 0,
    totalPoints: 100,
    tasksClosed: 0,
    tasksDone: 0,
    tasksTotal: 5,
    stages: [makeStage()],
    instance: { state: 'STOPPED' },
    commits: [],
    advisories: [],
    ...overrides,
  }
}
