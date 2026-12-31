import gql from 'gql-tag'
import type { AxiosInstance } from 'axios'
import type { BasicPayload, Control, EventAction, EventPayload } from '~/graphql/types'
import { gqlRequest } from './api'
import { EVENT_FIELDS } from './fragments'

/** Rows shown in the wrong-answer and copied-flag lists. */
export const CONTROL_LIST_LIMIT = 50

export const CONTROL_QUERY = gql`
  query Control($limit: Int) {
    control {
      event { ${EVENT_FIELDS} }
      defaultLifetimeMinutes
      maxInstances
      freezePercent
      solutionsOnDemand
      labs { slug number title format enabled solutionRevealed }
      teams { id name joinCode score flags createdAt }
      instances { labSlug teamId teamName port remainingSeconds }
      wrongAnswers(limit: $limit) { taskId labSlug prompt answer count }
      foreignFlags(limit: $limit) {
        labSlug
        stageKey
        submittedByTeamId
        submittedByTeamName
        ownerTeamId
        ownerTeamName
        createdAt
      }
    }
  }
`

// Exported template literal so the backend's document test can expand it (tests/test_frontend_documents.py).
export const BASIC = `ok error message`

export const EVENT_ACTION_MUTATION = gql`
  mutation EventAction($action: EventAction!, $durationMinutes: Int, $startAt: DateTime) {
    eventAction(
      action: $action
      durationMinutes: $durationMinutes
      startAt: $startAt
    ) {
      ${BASIC}
      event { ${EVENT_FIELDS} }
    }
  }
`

export const SET_LAB_ENABLED_MUTATION = gql`
  mutation SetLabEnabled($slug: String!, $enabled: Boolean!) {
    setLabEnabled(slug: $slug, enabled: $enabled) { ${BASIC} }
  }
`

export const APPLY_LAB_PRESET_MUTATION = gql`
  mutation ApplyLabPreset($preset: String!) {
    applyLabPreset(preset: $preset) { ${BASIC} }
  }
`

export const SET_SOLUTION_REVEALED_MUTATION = gql`
  mutation SetSolutionRevealed($slug: String!, $revealed: Boolean!) {
    setSolutionRevealed(slug: $slug, revealed: $revealed) { ${BASIC} }
  }
`

export const SET_SOLUTIONS_ON_DEMAND_MUTATION = gql`
  mutation SetSolutionsOnDemand($enabled: Boolean!) {
    setSolutionsOnDemand(enabled: $enabled) { ${BASIC} }
  }
`

export const SET_MAX_INSTANCES_MUTATION = gql`
  mutation SetMaxInstances($count: Int!) {
    setMaxInstances(count: $count) { ${BASIC} }
  }
`

export const SET_LEADERBOARD_FREEZE_MUTATION = gql`
  mutation SetLeaderboardFreeze($percent: Int) {
    setLeaderboardFreeze(percent: $percent) { ${BASIC} }
  }
`

export const SET_DEFAULT_LIFETIME_MUTATION = gql`
  mutation SetDefaultLifetime($minutes: Int!) {
    setDefaultLifetime(minutes: $minutes) { ${BASIC} }
  }
`

export const DELETE_TEAM_MUTATION = gql`
  mutation DeleteTeam($teamId: Int!) {
    deleteTeam(teamId: $teamId) { ${BASIC} }
  }
`

export const ACCEPT_ANSWER_MUTATION = gql`
  mutation AcceptAnswer($taskId: ID!, $answer: String!) {
    acceptAnswer(taskId: $taskId, answer: $answer) { ${BASIC} }
  }
`

export const STOP_TEAM_INSTANCE_MUTATION = gql`
  mutation StopTeamInstance($labSlug: String!, $teamId: Int!) {
    stopTeamInstance(labSlug: $labSlug, teamId: $teamId) { ${BASIC} }
  }
`

export type LabPreset = 'all' | 'none'

export default class ControlService {
  constructor(private readonly $axios: AxiosInstance) {}

  /** Null when the viewer is not staff. */
  async getControl(limit = CONTROL_LIST_LIMIT): Promise<Control | null> {
    const data = await gqlRequest<{ control: Control | null }>(this.$axios, CONTROL_QUERY, {
      limit,
    })
    return data.control ?? null
  }

  private async basic(query: string, field: string, variables: Record<string, unknown>) {
    const data = await gqlRequest<Record<string, BasicPayload>>(this.$axios, query, variables)
    return data[field]!
  }

  /** `startAt` (ISO date and time) is for SCHEDULE: the session then starts by itself at it. */
  async eventAction(
    action: EventAction,
    durationMinutes?: number | null,
    startAt?: string | null,
  ): Promise<EventPayload> {
    const data = await gqlRequest<{ eventAction: EventPayload }>(
      this.$axios,
      EVENT_ACTION_MUTATION,
      {
        action,
        durationMinutes: durationMinutes ?? null,
        startAt: startAt ?? null,
      },
    )
    return data.eventAction
  }

  setLabEnabled(slug: string, enabled: boolean): Promise<BasicPayload> {
    return this.basic(SET_LAB_ENABLED_MUTATION, 'setLabEnabled', { slug, enabled })
  }

  applyLabPreset(preset: LabPreset): Promise<BasicPayload> {
    return this.basic(APPLY_LAB_PRESET_MUTATION, 'applyLabPreset', { preset })
  }

  setSolutionRevealed(slug: string, revealed: boolean): Promise<BasicPayload> {
    return this.basic(SET_SOLUTION_REVEALED_MUTATION, 'setSolutionRevealed', { slug, revealed })
  }

  /** Lets teams open a lab's solution themselves, and then earn no more points on it. */
  setSolutionsOnDemand(enabled: boolean): Promise<BasicPayload> {
    return this.basic(SET_SOLUTIONS_ON_DEMAND_MUTATION, 'setSolutionsOnDemand', { enabled })
  }

  /** How many instances one team may run at once. */
  setMaxInstances(count: number): Promise<BasicPayload> {
    return this.basic(SET_MAX_INSTANCES_MUTATION, 'setMaxInstances', { count })
  }

  /** Share of the session time after which the leaderboard freezes; null: never. */
  setLeaderboardFreeze(percent: number | null): Promise<BasicPayload> {
    return this.basic(SET_LEADERBOARD_FREEZE_MUTATION, 'setLeaderboardFreeze', { percent })
  }

  setDefaultLifetime(minutes: number): Promise<BasicPayload> {
    return this.basic(SET_DEFAULT_LIFETIME_MUTATION, 'setDefaultLifetime', { minutes })
  }

  deleteTeam(teamId: number): Promise<BasicPayload> {
    return this.basic(DELETE_TEAM_MUTATION, 'deleteTeam', { teamId })
  }

  acceptAnswer(taskId: string, answer: string): Promise<BasicPayload> {
    return this.basic(ACCEPT_ANSWER_MUTATION, 'acceptAnswer', { taskId, answer })
  }

  stopTeamInstance(labSlug: string, teamId: number): Promise<BasicPayload> {
    return this.basic(STOP_TEAM_INSTANCE_MUTATION, 'stopTeamInstance', { labSlug, teamId })
  }
}
