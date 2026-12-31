// The facilitator's Control area is split into one page per section, at /control/<key>.
// The drawer lists them as a dropdown, in this order.

export interface ControlSection {
  key: 'session' | 'labs' | 'teams' | 'instances' | 'answers' | 'flags'
  icon: string
  /** Translation key of the page title and drawer label. */
  title: string
}

export type ControlSectionKey = ControlSection['key']

export const CONTROL_SECTIONS: ControlSection[] = [
  { key: 'session', icon: 'mdi-timer-cog-outline', title: 'control.session.title' },
  { key: 'labs', icon: 'mdi-flask-outline', title: 'control.labs.title' },
  { key: 'teams', icon: 'mdi-account-group-outline', title: 'control.teams.title' },
  { key: 'instances', icon: 'mdi-server-outline', title: 'control.instances.title' },
  { key: 'answers', icon: 'mdi-comment-question-outline', title: 'control.wrong.title' },
  { key: 'flags', icon: 'mdi-flag-remove-outline', title: 'control.foreign.title' },
]

export const DEFAULT_CONTROL_SECTION: ControlSectionKey = 'session'

export function controlPath(key: string): string {
  return `/control/${key}`
}

export function findControlSection(key: string): ControlSection | undefined {
  return CONTROL_SECTIONS.find((section) => section.key === key)
}
