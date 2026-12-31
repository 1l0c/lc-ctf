import type { NavTarget } from './routeMatch'
import { CONTROL_SECTIONS, controlPath } from './controlSections'
import { TOOLS, toolPath } from './toolbox/registry'

export interface NavItem extends NavTarget {
  key: string
  icon: string
  /** Translation key of the label. */
  label: string
  /** When set, the drawer shows the item as a dropdown of these pages. */
  children?: NavItem[]
}

export interface NavSection {
  key: string
  /** Translation key of the category header. */
  title: string
  staffOnly?: boolean
  items: NavItem[]
}

export const NAV_SECTIONS: NavSection[] = [
  {
    key: 'challenge',
    title: 'nav.sections.challenge',
    items: [
      {
        key: 'leaderboard',
        to: '/leaderboard',
        icon: 'mdi-trophy-outline',
        label: 'nav.leaderboard',
      },
      { key: 'labs', to: '/', match: ['/labs'], icon: 'mdi-flask-outline', label: 'nav.labs' },
    ],
  },
  {
    key: 'tools',
    title: 'nav.sections.tools',
    items: [
      {
        key: 'toolbox',
        to: '/toolbox',
        icon: 'mdi-toolbox-outline',
        label: 'nav.toolbox',
        children: TOOLS.map((tool) => ({
          key: `tool-${tool.key}`,
          to: toolPath(tool.key),
          icon: tool.icon,
          label: `toolbox.${tool.messages}.title`,
        })),
      },
    ],
  },
  {
    key: 'facilitator',
    title: 'nav.sections.facilitator',
    staffOnly: true,
    items: [
      {
        key: 'control',
        to: '/control',
        icon: 'mdi-tune-variant',
        label: 'nav.control',
        children: CONTROL_SECTIONS.map((section) => ({
          key: `control-${section.key}`,
          to: controlPath(section.key),
          icon: section.icon,
          label: section.title,
        })),
      },
    ],
  },
]

export function visibleSections(isStaff: boolean): NavSection[] {
  return NAV_SECTIONS.filter((section) => !section.staffOnly || isStaff)
}
