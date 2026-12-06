import { ApiError } from './api-error'

const RETRYABLE_STATUS = new Set([0, 429, 503, 504])

export function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  return failureCount < 1 && error instanceof ApiError && RETRYABLE_STATUS.has(error.status)
}

export function queryRetryDelay(attempt: number, error: unknown): number {
  if (error instanceof ApiError && error.retryAfter !== null) {
    return Math.min(error.retryAfter, 30) * 1000
  }
  return Math.min(1000 * 2 ** attempt, 30_000)
}
