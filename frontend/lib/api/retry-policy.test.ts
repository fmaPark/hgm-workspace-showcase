import { describe, expect, it } from 'vitest'
import { ApiError } from './api-error'
import { queryRetryDelay, shouldRetryQuery } from './retry-policy'

function apiError(status: number, retryAfter: number | null = null): ApiError {
  return new ApiError({ status, retryAfter, detail: '', code: null, validationErrors: [] })
}

describe('shouldRetryQuery', () => {
  it.each([0, 429, 503, 504])('%i 오류는 최대 한 번만 재시도한다', (status) => {
    expect(shouldRetryQuery(0, apiError(status))).toBe(true)
    expect(shouldRetryQuery(1, apiError(status))).toBe(false)
  })

  it.each([400, 401, 403, 404, 409, 422, 500, 502])('%i 오류는 재시도하지 않는다', (status) => {
    expect(shouldRetryQuery(0, apiError(status))).toBe(false)
  })

  it('HTTP 경계 밖의 오류는 재시도하지 않는다', () => {
    expect(shouldRetryQuery(0, new Error('mapper failed'))).toBe(false)
  })
})

describe('queryRetryDelay', () => {
  it('서버의 Retry-After를 우선하고 30초로 제한한다', () => {
    expect(queryRetryDelay(0, apiError(429, 5))).toBe(5000)
    expect(queryRetryDelay(0, apiError(503, 60))).toBe(30_000)
  })

  it('서버 힌트가 없으면 지수 백오프를 쓴다', () => {
    expect(queryRetryDelay(0, apiError(503))).toBe(1000)
    expect(queryRetryDelay(2, apiError(503))).toBe(4000)
  })
})
