import { describe, expect, it } from 'vitest'
import { ApiError, toApiError } from './api-error'

function httpError(status: number, data: unknown, retryAfter?: string): Error {
  return Object.assign(new Error('request failed'), {
    isAxiosError: true,
    response: { data, headers: retryAfter ? { 'Retry-After': retryAfter } : {}, status },
  })
}

describe('toApiError', () => {
  it('서버 상태·코드·재시도 지연과 사람이 읽을 오류를 보존한다', () => {
    const error = toApiError(httpError(429, {
      detail: '잠시 후 다시 시도해 주세요.',
      code: 'UPSTREAM_RATE_LIMITED',
    }, '5'))

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 429,
      detail: '잠시 후 다시 시도해 주세요.',
      code: 'UPSTREAM_RATE_LIMITED',
      retryAfter: 5,
    })
  })

  it('422 필드 오류를 잃지 않고 보존한다', () => {
    const issue = { loc: ['body', 'quiz', 0, 'answer'], msg: '필수 항목입니다.', type: 'missing' }

    const error = toApiError(httpError(422, { detail: [issue] }))

    expect(error.validationErrors).toEqual([issue])
    expect(error.detail).toBe('필수 항목입니다.')
  })

  it('응답이 없는 연결 실패는 상태 0으로 구분한다', () => {
    const error = toApiError(Object.assign(new Error('Network Error'), { isAxiosError: true }))

    expect(error).toMatchObject({ status: 0, detail: '', code: null, retryAfter: null })
  })

  it('HTTP 날짜 형식의 Retry-After를 초로 해석한다', () => {
    const now = Date.parse('2026-11-18T00:00:00Z')
    const error = toApiError(httpError(503, { detail: '점검 중입니다.' }, 'Wed, 18 Nov 2026 00:00:08 GMT'), now)

    expect(error.retryAfter).toBe(8)
  })

  it('이미 변환한 오류는 다시 감싸지 않는다', () => {
    const error = toApiError(httpError(403, { detail: '권한이 없습니다.' }))

    expect(toApiError(error)).toBe(error)
  })
})
