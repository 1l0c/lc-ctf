import gql from 'gql-tag'
import type { AxiosInstance } from 'axios'
import type {
  Advisory,
  AnswerPayload,
  BasicPayload,
  Commit,
  HintPayload,
  Lab,
} from '~/graphql/types'
import { gqlRequest } from './api'
import { LAB_STATE_FIELDS, LAB_STATIC_FIELDS } from './fragments'

export const LABS_QUERY = gql`
  query Labs {
    labs {
      slug
      number
      title
      category
      tag
      difficulty
      format
      teamPoints
      totalPoints
      tasksDone
      tasksTotal
      tasksClosed
      instance {
        state
      }
      stages {
        key
        title
        value
        solves
        flagCaptured
      }
    }
  }
`

export const LAB_QUERY = gql`
  query Lab($slug: String!) {
    lab(slug: $slug) {
      ${LAB_STATIC_FIELDS}
      ${LAB_STATE_FIELDS}
    }
  }
`

export const LAB_STATE_QUERY = gql`
  query LabState($slug: String!) {
    lab(slug: $slug) {
      ${LAB_STATE_FIELDS}
    }
  }
`

export const SUBMIT_ANSWER_MUTATION = gql`
  mutation SubmitAnswer($taskId: ID!, $answer: String!) {
    submitAnswer(taskId: $taskId, answer: $answer) {
      ok
      error
      message
      correct
      pointsAwarded
      cooldownSeconds
      lab { ${LAB_STATE_FIELDS} }
    }
  }
`

export const SUBMIT_FIX_MUTATION = gql`
  mutation SubmitFix($taskId: ID!, $optionId: ID!) {
    submitFix(taskId: $taskId, optionId: $optionId) {
      ok
      error
      message
      correct
      pointsAwarded
      cooldownSeconds
      lab { ${LAB_STATE_FIELDS} }
    }
  }
`

export const TAKE_HINT_MUTATION = gql`
  mutation TakeTaskHint($taskId: ID!) {
    takeTaskHint(taskId: $taskId) {
      ok
      error
      message
      hint
    }
  }
`

export const OPEN_SOLUTION_MUTATION = gql`
  mutation OpenSolution($labSlug: String!) {
    openSolution(labSlug: $labSlug) {
      ok
      error
      message
    }
  }
`

/** Visible labs with how many commits and advisories they ship (commit and advisory viewers). */
export const LAB_MATERIAL_INDEX_QUERY = gql`
  query LabMaterialIndex {
    labs {
      slug
      number
      title
      commits {
        hash
      }
      advisories {
        id
      }
    }
  }
`

export const LAB_COMMITS_QUERY = gql`
  query LabCommits($slug: String!) {
    lab(slug: $slug) {
      slug
      commits {
        hash
        author
        date
        message
        diff
      }
    }
  }
`

export const LAB_ADVISORIES_QUERY = gql`
  query LabAdvisories($slug: String!) {
    lab(slug: $slug) {
      slug
      advisories {
        id
        package
        severity
        affected
        fixed
        title
        published
        body
      }
    }
  }
`

/** A lab in the commit and advisory viewers' lab picker. */
export interface LabMaterialSummary {
  slug: string
  number: number
  title: string
  commitCount: number
  advisoryCount: number
}

/** The lab fields of the Labs page. */
export type LabSummary = Pick<
  Lab,
  | 'slug'
  | 'number'
  | 'title'
  | 'category'
  | 'tag'
  | 'difficulty'
  | 'format'
  | 'teamPoints'
  | 'totalPoints'
  | 'tasksDone'
  | 'tasksTotal'
  | 'tasksClosed'
  | 'stages'
> & { instance?: Pick<Lab['instance'], 'state'> | null }

export default class LabsService {
  constructor(private readonly $axios: AxiosInstance) {}

  async getLabs(): Promise<LabSummary[]> {
    const data = await gqlRequest<{ labs: LabSummary[] }>(this.$axios, LABS_QUERY)
    return data.labs
  }

  /** Visible labs and how much commit history and how many advisories each has. */
  async getLabMaterialIndex(): Promise<LabMaterialSummary[]> {
    const data = await gqlRequest<{
      labs: (Pick<Lab, 'slug' | 'number' | 'title'> & {
        commits: Pick<Commit, 'hash'>[]
        advisories: Pick<Advisory, 'id'>[]
      })[]
    }>(this.$axios, LAB_MATERIAL_INDEX_QUERY)
    return data.labs.map((lab) => ({
      slug: lab.slug,
      number: lab.number,
      title: lab.title,
      commitCount: lab.commits.length,
      advisoryCount: lab.advisories.length,
    }))
  }

  /** A lab's commits, newest first; null when the lab is not visible. */
  async getLabCommits(slug: string): Promise<Commit[] | null> {
    const data = await gqlRequest<{ lab: { commits: Commit[] } | null }>(
      this.$axios,
      LAB_COMMITS_QUERY,
      { slug },
    )
    return data.lab?.commits ?? null
  }

  /** A lab's advisories; null when the lab is not visible. */
  async getLabAdvisories(slug: string): Promise<Advisory[] | null> {
    const data = await gqlRequest<{ lab: { advisories: Advisory[] } | null }>(
      this.$axios,
      LAB_ADVISORIES_QUERY,
      { slug },
    )
    return data.lab?.advisories ?? null
  }

  async getLab(slug: string): Promise<Lab | null> {
    const data = await gqlRequest<{ lab: Lab | null }>(this.$axios, LAB_QUERY, { slug })
    return data.lab
  }

  /** The changing part of a lab (tasks, stages, instance, solution), for polling. */
  async getLabState(slug: string): Promise<Partial<Lab> | null> {
    const data = await gqlRequest<{ lab: Partial<Lab> | null }>(this.$axios, LAB_STATE_QUERY, {
      slug,
    })
    return data.lab
  }

  async submitAnswer(taskId: string, answer: string): Promise<AnswerPayload> {
    const data = await gqlRequest<{ submitAnswer: AnswerPayload }>(
      this.$axios,
      SUBMIT_ANSWER_MUTATION,
      { taskId, answer },
    )
    return data.submitAnswer
  }

  async submitFix(taskId: string, optionId: string): Promise<AnswerPayload> {
    const data = await gqlRequest<{ submitFix: AnswerPayload }>(this.$axios, SUBMIT_FIX_MUTATION, {
      taskId,
      optionId,
    })
    return data.submitFix
  }

  /** Takes the hint of one task (a question's own hint, or the stage's hint on the flag task). */
  async takeHint(taskId: string): Promise<HintPayload> {
    const data = await gqlRequest<{ takeTaskHint: HintPayload }>(this.$axios, TAKE_HINT_MUTATION, {
      taskId,
    })
    return data.takeTaskHint
  }

  /** Shows the solution to the team, which then earns no more points on the lab. */
  async openSolution(labSlug: string): Promise<BasicPayload> {
    const data = await gqlRequest<{ openSolution: BasicPayload }>(
      this.$axios,
      OPEN_SOLUTION_MUTATION,
      { labSlug },
    )
    return data.openSolution
  }
}
