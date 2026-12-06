/**
 * 전자결재 RJSF 양식 정의 타입 / 직렬화 계약
 *
 * 플랜 §2.1~2.3 데이터 계약:
 * - 양식 정의(FormSchemaDefinition)는 백엔드 `approval_form_templates.fields`(JSON/text)에 저장.
 * - 기안 데이터(formData)는 `approval_requests.content`(JSON)에 저장.
 * - 기안 생성 시점의 정의 스냅샷은 `approval_requests.form_snapshot`(JSON)에 핀(pin).
 *
 * @see docs/features/apv/functional-spec.md FORM-05, FORM-07, FORM-08
 */

import type { RJSFSchema, UiSchema } from '@rjsf/utils'

/** 우리 정의 포맷 버전(엔진 호환 체크용). schema/uiSchema 구조가 바뀌면 올린다. */
export const FORM_ENGINE_VERSION = '1.0'

/** §1.4 기준 컴포넌트 세트 (잠정 SoT) */
export type BuilderComponentType =
  | 'text'
  | 'textarea'
  | 'number'
  | 'currency'
  | 'date'
  | 'dateRange'
  | 'select'
  | 'radio'
  | 'checkboxes'
  | 'boolean'
  | 'table'
  | 'heading'
  | 'divider'
  | 'staticText'

/** 빌더가 캔버스에서 다루는 컴포넌트 인스턴스(직렬화 보조용 메타). */
export interface BuilderComponentInstance {
  /** 빌더 내부 고유 id (DnD/선택용) */
  id: string
  type: BuilderComponentType
  /** 필드 키 = JSON Schema properties의 키. 양식 내 유일해야 함(플랜 §2.8). */
  key: string
  label: string
  /** 타입별 속성(레이아웃 width, options, currencyCode 등). schema/uiSchema로 직렬화. */
  props?: Record<string, unknown>
}

export interface FormMeta {
  /** 빌더 표현용 인스턴스 목록(레이아웃 힌트 등). 렌더는 schema/uiSchema만 사용. */
  components?: BuilderComponentInstance[]
  /** 양식 안내(작성 화면 노출). 백엔드에 별도 컬럼이 없어 `fields`(=정의) 내부에 함께 저장. */
  guide?: string
  updatedAt?: string
  updatedBy?: number
}

/** 양식 정의 전체. `fields` 컬럼에 이 객체가 JSON 문자열로 저장된다. */
export interface FormSchemaDefinition {
  /** 정수 버전. 템플릿 저장 시마다 +1 (플랜 §2.3). */
  version: number
  engineVersion: string
  schema: RJSFSchema
  uiSchema: UiSchema
  meta: FormMeta
}

/** 렌더 모드: 작성(입력) vs 조회(읽기 전용). */
export type FormRenderMode = 'edit' | 'read'

/** 빈 양식 정의(빌더 신규 진입용). */
export function createEmptyDefinition(): FormSchemaDefinition {
  return {
    version: 1,
    engineVersion: FORM_ENGINE_VERSION,
    schema: { type: 'object', properties: {} },
    uiSchema: { 'ui:order': [] },
    meta: { components: [] },
  }
}

/**
 * 정의를 DB 저장용 text(JSON 문자열)로 직렬화.
 * 백엔드 `fields`/`form_snapshot` 컬럼이 text JSON을 받는다는 계약(플랜 §2.1).
 */
export function serializeDefinition(def: FormSchemaDefinition): string {
  return JSON.stringify(def)
}

/**
 * DB의 text/JSON 값을 정의로 역직렬화.
 * - 정의가 없거나(레거시 markdown만 존재) 파싱 실패 시 null → 렌더러가 markdown fallback 판단(플랜 §2.6).
 * - 백엔드가 JSON 컬럼을 객체로 반환하는 경우도 허용(문자열/객체 모두 수용).
 */
export function parseDefinition(
  raw: string | FormSchemaDefinition | null | undefined,
): FormSchemaDefinition | null {
  if (raw == null) return null
  let obj: unknown = raw
  if (typeof raw === 'string') {
    const trimmed = raw.trim()
    if (!trimmed) return null
    try {
      obj = JSON.parse(trimmed)
    } catch {
      // 레거시 markdown 문자열 등 — 정의 아님
      return null
    }
  }
  if (!isFormSchemaDefinition(obj)) return null
  return obj
}

/** 런타임 형태 가드(최소 검증). */
export function isFormSchemaDefinition(value: unknown): value is FormSchemaDefinition {
  if (typeof value !== 'object' || value === null) return false
  const v = value as Record<string, unknown>
  return (
    typeof v.version === 'number' &&
    typeof v.schema === 'object' &&
    v.schema !== null &&
    typeof v.uiSchema === 'object' &&
    v.uiSchema !== null
  )
}

/**
 * meta.components에만 남아 있는 placeholder를 uiSchema로 끌어올린다.
 *
 * 직렬화가 타입별 ui:options로 placeholder를 덮어쓰던 시기에 저장된 정의는 uiSchema에
 * placeholder가 없다. 저장본을 손대지 않고도 작성 화면에 보이도록 렌더 직전에 채운다.
 * 이미 uiSchema에 값이 있으면 그대로 둔다 — 저장본이 항상 우선이다.
 */
export function withComponentPlaceholders(def: FormSchemaDefinition): FormSchemaDefinition {
  const components = def.meta?.components
  if (!components || components.length === 0) return def

  let uiSchema: UiSchema | null = null
  for (const c of components) {
    const placeholder = (c.props?.placeholder as string) || undefined
    if (!placeholder) continue
    const existing = (def.uiSchema[c.key] ?? {}) as UiSchema
    const options = (existing['ui:options'] ?? {}) as Record<string, unknown>
    if (options.placeholder || existing['ui:placeholder']) continue
    if (!uiSchema) uiSchema = { ...def.uiSchema }
    uiSchema[c.key] = { ...existing, 'ui:options': { ...options, placeholder } }
  }

  return uiSchema ? { ...def, uiSchema } : def
}

/** 기안의 렌더 정의 선택: form_snapshot(핀) 우선, 없으면 live 템플릿 정의(플랜 §2.3-3). */
export function resolveRenderDefinition(
  snapshot: string | FormSchemaDefinition | null | undefined,
  liveDefinition: string | FormSchemaDefinition | null | undefined,
): FormSchemaDefinition | null {
  return parseDefinition(snapshot) ?? parseDefinition(liveDefinition)
}
