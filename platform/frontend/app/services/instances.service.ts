import gql from 'gql-tag'
import type { AxiosInstance } from 'axios'
import type { InstancePayload } from '~/graphql/types'
import { gqlRequest } from './api'
import { INSTANCE_FIELDS } from './fragments'

const payload = (name: string) => gql`
  mutation ${name[0]!.toUpperCase()}${name.slice(1)}($labSlug: String!) {
    ${name}(labSlug: $labSlug) {
      ok
      error
      message
      instance { ${INSTANCE_FIELDS} }
      running { labSlug labTitle }
    }
  }
`

export const START_INSTANCE_MUTATION = payload('startInstance')
export const EXTEND_INSTANCE_MUTATION = payload('extendInstance')
export const RESTART_INSTANCE_MUTATION = payload('restartInstance')
export const STOP_INSTANCE_MUTATION = payload('stopInstance')

export type InstanceAction = 'start' | 'extend' | 'restart' | 'stop'

const MUTATIONS: Record<InstanceAction, [string, string]> = {
  start: [START_INSTANCE_MUTATION, 'startInstance'],
  extend: [EXTEND_INSTANCE_MUTATION, 'extendInstance'],
  restart: [RESTART_INSTANCE_MUTATION, 'restartInstance'],
  stop: [STOP_INSTANCE_MUTATION, 'stopInstance'],
}

export default class InstancesService {
  constructor(private readonly $axios: AxiosInstance) {}

  async run(action: InstanceAction, labSlug: string): Promise<InstancePayload> {
    const [query, field] = MUTATIONS[action]
    const data = await gqlRequest<Record<string, InstancePayload>>(this.$axios, query, { labSlug })
    return data[field]!
  }

  start(labSlug: string) {
    return this.run('start', labSlug)
  }

  extend(labSlug: string) {
    return this.run('extend', labSlug)
  }

  restart(labSlug: string) {
    return this.run('restart', labSlug)
  }

  stop(labSlug: string) {
    return this.run('stop', labSlug)
  }
}
