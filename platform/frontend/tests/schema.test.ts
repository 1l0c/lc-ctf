// @vitest-environment node
// Every document the services send must be valid against the contract (platform/schema.graphql)
// and stay under the backend's depth limit (8) and alias limit (30).
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import {
  buildSchema,
  Kind,
  parse,
  validate,
  type OperationDefinitionNode,
  type SelectionSetNode,
} from 'graphql'
import * as control from '~/services/control.service'
import * as event from '~/services/event.service'
import * as instances from '~/services/instances.service'
import * as labs from '~/services/labs.service'
import * as leaderboard from '~/services/leaderboard.service'
import * as team from '~/services/team.service'

const schema = buildSchema(
  readFileSync(fileURLToPath(new URL('../../schema.graphql', import.meta.url)), 'utf8'),
)

const documents = Object.entries({
  ...event,
  ...instances,
  ...labs,
  ...team,
  ...leaderboard,
  ...control,
}).filter(([name, value]) => typeof value === 'string' && /_(QUERY|MUTATION)$/.test(name)) as [
  string,
  string,
][]

function depth(set: SelectionSetNode | undefined): number {
  if (!set) return 0
  return Math.max(
    0,
    ...set.selections.map((s) => (s.kind === Kind.FIELD ? 1 + depth(s.selectionSet) : 0)),
  )
}

function aliases(set: SelectionSetNode | undefined): number {
  if (!set) return 0
  return set.selections.reduce(
    (n, s) => n + (s.kind === Kind.FIELD ? (s.alias ? 1 : 0) + aliases(s.selectionSet) : 0),
    0,
  )
}

describe('GraphQL documents', () => {
  it('finds every service document', () => {
    expect(documents.length).toBeGreaterThanOrEqual(26)
  })

  it.each(documents)('%s is valid against the schema and within limits', (_name, source) => {
    const doc = parse(source)
    expect(validate(schema, doc)).toEqual([])
    const op = doc.definitions[0] as OperationDefinitionNode
    expect(depth(op.selectionSet)).toBeLessThanOrEqual(8)
    expect(aliases(op.selectionSet)).toBeLessThanOrEqual(30)
  })
})
