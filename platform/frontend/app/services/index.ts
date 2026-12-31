import type { AxiosInstance } from 'axios'
import ControlService from './control.service'
import EventService from './event.service'
import InstancesService from './instances.service'
import LabsService from './labs.service'
import LeaderboardService from './leaderboard.service'
import TeamService from './team.service'

export interface Services {
  team: TeamService
  event: EventService
  labs: LabsService
  instances: InstancesService
  leaderboard: LeaderboardService
  control: ControlService
}

export function createServices($axios: AxiosInstance): Services {
  return {
    team: new TeamService($axios),
    event: new EventService($axios),
    labs: new LabsService($axios),
    instances: new InstancesService($axios),
    leaderboard: new LeaderboardService($axios),
    control: new ControlService($axios),
  }
}

let current: Services | null = null

/** Called once by the api plugin (and by tests with fakes). */
export function setServices(services: Services | null): void {
  current = services
}

export function useServices(): Services {
  if (!current) throw new Error('API services are not initialised')
  return current
}
