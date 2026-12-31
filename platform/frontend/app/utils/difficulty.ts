/** Difficulty pills use the severity colours: easy sky, medium amber, hard orange, insane red. */
export type PillTone = 'sky' | 'amber' | 'orange' | 'red' | 'neutral'

export const DIFFICULTIES = ['easy', 'medium', 'hard', 'insane'] as const
export type Difficulty = (typeof DIFFICULTIES)[number]

export function isDifficulty(value: string): value is Difficulty {
  return (DIFFICULTIES as readonly string[]).includes(value)
}

export function difficultyTone(difficulty: string): PillTone {
  switch (difficulty) {
    case 'easy':
      return 'sky'
    case 'medium':
      return 'amber'
    case 'hard':
      return 'orange'
    case 'insane':
      return 'red'
    default:
      return 'neutral'
  }
}
