import gql from 'gql-tag'
import type { AxiosInstance } from 'axios'
import type { Event, Viewer } from '~/graphql/types'
import { gqlRequest } from './api'
import { EVENT_FIELDS, TEAM_FIELDS } from './fragments'

export const EVENT_QUERY = gql`
  query Event {
    event { ${EVENT_FIELDS} }
  }
`

/** The app shell's poll: the event timer plus the viewer's team and score, in one request. */
export const SESSION_QUERY = gql`
  query Session {
    event { ${EVENT_FIELDS} }
    viewer {
      isStaff
      team { ${TEAM_FIELDS} }
    }
  }
`

export interface SessionData {
  event: Event
  viewer: Viewer
}

export default class EventService {
  constructor(private readonly $axios: AxiosInstance) {}

  async getEvent(): Promise<Event> {
    const data = await gqlRequest<{ event: Event }>(this.$axios, EVENT_QUERY)
    return data.event
  }

  async getSession(): Promise<SessionData> {
    return gqlRequest<SessionData>(this.$axios, SESSION_QUERY)
  }
}
