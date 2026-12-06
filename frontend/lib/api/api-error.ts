import type { ValidationError } from './types'

interface ErrorBody {
  detail?: unknown
  code?: unknown
  [key: string]: unknown
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function errorBody(value: unknown): ErrorBody {
  return isRecord(value) ? value : {}
}

function validationErrors(value: unknown): ValidationError[] {
  if (!Array.isArray(value)) return []
  return value.filter((entry): entry is ValidationError =>
    isRecord(entry) && typeof entry.msg === 'string' && Array.isArray(entry.loc),
  )
}

function detailMessage(value: unknown): string {
  if (typeof value === 'string') return value.trim()
  if (isRecord(value)) {
    const message = value.message ?? value.msg
    return typeof message === 'string' ? message.trim() : ''
  }
  if (Array.isArray(value)) {
    return value.map((entry) => {
      if (typeof entry === 'string') return entry.trim()
      if (isRecord(entry) && typeof entry.msg === 'string') return entry.msg.trim()
      return ''
    }).filter(Boolean).join(' / ')
  }
  return ''
}

function retryAfterSeconds(value: unknown, now: number): number | null {
  if (typeof value !== 'string') return null
  const seconds = Number(value.trim())
  if (value.trim() && Number.isFinite(seconds) && seconds >= 0) return seconds
  const date = Date.parse(value)
  return Number.isNaN(date) ? null : Math.max(0, Math.ceil((date - now) / 1000))
}

function retryAfterHeader(headers: unknown): unknown {
  if (!isRecord(headers)) return null
  return Object.entries(headers).find(([name]) => name.toLowerCase() === 'retry-after')?.[1]
}

/** HTTP 경계에서 한 번만 만드는 오류. response는 기존 화면의 단계적 이전을 위해 유지한다. */
export class ApiError extends Error {
  readonly status: number
  readonly detail: string
  readonly code: string | null
  readonly retryAfter: number | null
  readonly validationErrors: ValidationError[]
  readonly response?: { status: number; data: unknown }

  constructor(options: {
    status: number
    detail: string
    code: string | null
    retryAfter: number | null
    validationErrors: ValidationError[]
    response?: { status: number; data: unknown }
    cause?: unknown
  }) {
    super(options.detail || '요청을 처리하지 못했습니다.', { cause: options.cause })
    this.name = 'ApiError'
    this.status = options.status
    this.detail = options.detail
    this.code = options.code
    this.retryAfter = options.retryAfter
    this.validationErrors = options.validationErrors
    this.response = options.response
  }
}

export function toApiError(error: unknown, now = Date.now()): ApiError {
  if (error instanceof ApiError) return error
  if (!isRecord(error) || error.isAxiosError !== true) {
    return new ApiError({ status: 0, detail: '', code: null, retryAfter: null, validationErrors: [], cause: error })
  }

  const response = isRecord(error.response) ? error.response : null
  const status = typeof response?.status === 'number' ? response.status : 0
  const body = errorBody(response?.data)
  const detail = detailMessage(body.detail)
  const code = typeof body.code === 'string' ? body.code : null

  return new ApiError({
    status,
    detail,
    code,
    retryAfter: retryAfterSeconds(retryAfterHeader(response?.headers), now),
    validationErrors: validationErrors(body.detail),
    response: response ? { status, data: response.data } : undefined,
    cause: error,
  })
}
