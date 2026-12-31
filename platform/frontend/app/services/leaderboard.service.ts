import gql from 'gql-tag'
import type { AxiosInstance } from 'axios'
import type { Leaderboard } from '~/graphql/types'
import { gqlRequest } from './api'

export const LEADERBOARD_QUERY = gql`
  query Leaderboard {
    leaderboard {
      frozen
      frozenAt
      rows {
        rank
        teamId
        teamName
        score
        flags
        fixes
        hints
        lastFlagAt
        isViewer
      }
      labs {
        slug
        title
        stages {
          key
          value
          solves
        }
      }
    }
  }
`

export default class LeaderboardService {
  constructor(private readonly $axios: AxiosInstance) {}

  async getLeaderboard(): Promise<Leaderboard> {
    const data = await gqlRequest<{ leaderboard: Leaderboard }>(this.$axios, LEADERBOARD_QUERY)
    return data.leaderboard
  }
}
