// The drawer's Toolbox dropdown lists one entry per tool, in this order, and each tool has its
// own page at /toolbox/<key>. The encoders and the Django signer run entirely in the browser and
// send nothing to the server; the commit and advisory viewers read lab material (lab.toml
// [[commits]] and [[advisories]], served as Lab.commits / Lab.advisories) for the labs the viewer
// can see, and take `?lab=<slug>` to preselect a lab.
//
// Adding a tool (extension point)
// -------------------------------
// 1. Put the logic in a pure module under app/utils/toolbox/ and test it against known vectors.
// 2. Write the tool body as a component in components/toolbox/ (see Base64Tool.vue): text rendering only,
//    errors through ToolError, results through ToolOutput.
// 3. Add an entry below with its translation keys under `toolbox.<messages>` in i18n/messages/en.json
//    (`title` and `description`; `messages` is the key in camelCase, since URL keys use hyphens).
import type { Component } from 'vue'
import AdvisoryViewerTool from '~/components/toolbox/AdvisoryViewerTool.vue'
import Base64Tool from '~/components/toolbox/Base64Tool.vue'
import CommitViewerTool from '~/components/toolbox/CommitViewerTool.vue'
import DjangoSignerTool from '~/components/toolbox/DjangoSignerTool.vue'
import HashTool from '~/components/toolbox/HashTool.vue'
import JsonTool from '~/components/toolbox/JsonTool.vue'
import TimestampTool from '~/components/toolbox/TimestampTool.vue'
import UrlTool from '~/components/toolbox/UrlTool.vue'

export interface ToolDefinition {
  /** Stable id, used in the URL (/toolbox/<key>). */
  key: string
  /** i18n key under `toolbox.` holding `title` and `description` ([a-z0-9], camelCase). */
  messages: string
  icon: string
  component: Component
  /** Reads lab material from the server instead of running only on what the user types. */
  labData?: boolean
}

export const TOOLS: ToolDefinition[] = [
  { key: 'base64', messages: 'base64', icon: 'mdi-swap-horizontal', component: Base64Tool },
  { key: 'url', messages: 'url', icon: 'mdi-link-variant', component: UrlTool },
  { key: 'hash', messages: 'hash', icon: 'mdi-pound', component: HashTool },
  { key: 'json', messages: 'json', icon: 'mdi-code-json', component: JsonTool },
  { key: 'timestamp', messages: 'timestamp', icon: 'mdi-clock-outline', component: TimestampTool },
  {
    key: 'django-signer',
    messages: 'djangoSigner',
    icon: 'mdi-draw-pen',
    component: DjangoSignerTool,
  },
  {
    key: 'commit-viewer',
    messages: 'commitViewer',
    icon: 'mdi-source-commit',
    component: CommitViewerTool,
    labData: true,
  },
  {
    key: 'advisory-viewer',
    messages: 'advisoryViewer',
    icon: 'mdi-shield-alert-outline',
    component: AdvisoryViewerTool,
    labData: true,
  },
]

export function toolPath(key: string, query: Record<string, string> = {}): string {
  const search = new URLSearchParams(query).toString()
  return `/toolbox/${key}${search ? `?${search}` : ''}`
}

export function findTool(key: string): ToolDefinition | undefined {
  return TOOLS.find((tool) => tool.key === key)
}
