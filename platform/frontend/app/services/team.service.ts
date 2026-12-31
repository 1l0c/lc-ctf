import gql from 'gql-tag'
import type { AxiosInstance } from 'axios'
import type { BasicPayload, TeamPayload, Viewer } from '~/graphql/types'
import { gqlRequest } from './api'
import { TEAM_FIELDS } from './fragments'

export const VIEWER_QUERY = gql`
  query Viewer {
    viewer {
      isStaff
      team { ${TEAM_FIELDS} }
    }
  }
`

export const CREATE_TEAM_MUTATION = gql`
  mutation CreateTeam($name: String!) {
    createTeam(name: $name) {
      ok
      error
      message
      team { ${TEAM_FIELDS} }
    }
  }
`

export const JOIN_TEAM_MUTATION = gql`
  mutation JoinTeam($code: String!) {
    joinTeam(code: $code) {
      ok
      error
      message
      team { ${TEAM_FIELDS} }
    }
  }
`

export const LEAVE_TEAM_MUTATION = gql`
  mutation LeaveTeam {
    leaveTeam {
      ok
      error
      message
    }
  }
`

export default class TeamService {
  constructor(private readonly $axios: AxiosInstance) {}

  async getViewer(): Promise<Viewer> {
    const data = await gqlRequest<{ viewer: Viewer }>(this.$axios, VIEWER_QUERY)
    return data.viewer
  }

  async createTeam(name: string): Promise<TeamPayload> {
    const data = await gqlRequest<{ createTeam: TeamPayload }>(this.$axios, CREATE_TEAM_MUTATION, {
      name,
    })
    return data.createTeam
  }

  async joinTeam(code: string): Promise<TeamPayload> {
    const data = await gqlRequest<{ joinTeam: TeamPayload }>(this.$axios, JOIN_TEAM_MUTATION, {
      code,
    })
    return data.joinTeam
  }

  async leaveTeam(): Promise<BasicPayload> {
    const data = await gqlRequest<{ leaveTeam: BasicPayload }>(this.$axios, LEAVE_TEAM_MUTATION)
    return data.leaveTeam
  }
}
