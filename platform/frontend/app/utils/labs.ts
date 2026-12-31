import type { Lab, Task, TaskKind } from '~/graphql/types'

const KIND_ORDER: Record<TaskKind, number> = { QUESTION: 0, FLAG: 1, FIX: 2 }

/** Questions first, then the flag, then fix tasks; the server order is kept within a kind. */
export function sortTasks<T extends Pick<Task, 'kind'>>(tasks: readonly T[]): T[] {
  return tasks
    .map((task, index) => ({ task, index }))
    .sort((a, b) => KIND_ORDER[a.task.kind] - KIND_ORDER[b.task.kind] || a.index - b.index)
    .map(({ task }) => task)
}

/**
 * A guided lab is solved once every task is done: questions, flag and fix, not the flag
 * alone. A chained lab is solved once every stage's flag is captured.
 */
export function isLabSolved(
  lab: Pick<Lab, 'tasksDone' | 'tasksTotal' | 'format'> & {
    stages: Pick<Lab['stages'][number], 'flagCaptured'>[]
  },
): boolean {
  if (lab.format === 'CHAINED')
    return lab.stages.length > 0 && lab.stages.every((stage) => stage.flagCaptured)
  return lab.tasksTotal > 0 && lab.tasksDone >= lab.tasksTotal
}

/**
 * A lab is finished when the team has nothing left to do on it but did not get everything
 * right: some task is closed (a question out of attempts, a fix answered wrongly).
 */
export function isLabFinished(lab: Pick<Lab, 'tasksDone' | 'tasksTotal' | 'tasksClosed'>): boolean {
  return (
    lab.tasksTotal > 0 && lab.tasksClosed > 0 && lab.tasksDone + lab.tasksClosed >= lab.tasksTotal
  )
}

/** Groups labs by category, keeping the order of first appearance (labs come ordered by number). */
export function groupByCategory<T extends Pick<Lab, 'category'>>(
  labs: readonly T[],
): { category: string; labs: T[] }[] {
  const groups = new Map<string, T[]>()
  for (const lab of labs) {
    const list = groups.get(lab.category) ?? []
    list.push(lab)
    groups.set(lab.category, list)
  }
  return [...groups.entries()].map(([category, items]) => ({ category, labs: items }))
}
