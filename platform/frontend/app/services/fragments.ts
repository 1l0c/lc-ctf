// Shared selections, interpolated into the gql-tag documents of the services.

export const TEAM_FIELDS = `
  id
  name
  joinCode
  score
  rank
`

export const EVENT_FIELDS = `
  state
  endsAt
  remainingSeconds
  startsAt
  startsInSeconds
  frozen
  freezesInSeconds
  registeredTeams
`

export const INSTANCE_FIELDS = `
  state
  url
  port
  expiresAt
  remainingSeconds
`

/** Everything on the lab page that changes while a team plays; polled every few seconds. */
export const LAB_STATE_FIELDS = `
  slug
  enabled
  solution
  takeaway
  solutionAnswers { stageTitle prompt answer }
  solutionFixes { stageTitle prompt diff why explanation }
  canOpenSolution
  solutionOpened
  teamPoints
  tasksDone
  tasksTotal
  solvers { teamId teamName solvedAt isViewer }
  instance { ${INSTANCE_FIELDS} }
  stages {
    key
    title
    value
    solves
    flagCaptured
    tasks {
      id
      kind
      prompt
      formatHint
      answerMask
      hasHint
      hintTaken
      hint
      hintCost
      points
      done
      locked
      canAttempt
      cooldownSeconds
      attemptsLeft
      myAnswer
      explanation
      options { id diff why correct chosen }
    }
  }
`

/** The parts of a lab that do not change during a session; loaded once per page visit. */
export const LAB_STATIC_FIELDS = `
  slug
  number
  title
  category
  tag
  difficulty
  format
  lifetimeMinutes
  description
  sourceFiles { path content language }
  commits { hash }
  advisories { id }
`
