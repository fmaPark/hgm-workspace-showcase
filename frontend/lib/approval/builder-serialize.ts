/**
 * 빌더 컴포넌트 ↔ FormSchemaDefinition 직렬화 (플랜 §2.1, §2.8)
 *
 * - 캔버스의 BuilderComponentInstance[] → schema/uiSchema/meta 로 직렬화.
 * - meta.components 에 인스턴스를 함께 저장해 편집 시 무손실 역직렬화한다.
 * - ui:order 는 항상 명시 생성, 필드 키 유일성은 빌더가 보장(여기선 중복 탐지 헬퍼 제공).
 */

import type { RJSFSchema, UiSchema } from '@rjsf/utils'
import {
  FORM_ENGINE_VERSION,
  type BuilderComponentInstance,
  type BuilderComponentType,
  type FormSchemaDefinition,
} from '@/lib/approval/form-schema-types'

/* ─── 팔레트 정의 ─── */

export interface PaletteEntry {
  type: BuilderComponentType
  label: string
  group: 'basic' | 'layout'
}

export const BUILDER_PALETTE: PaletteEntry[] = [
  { type: 'text', label: '단문 텍스트', group: 'basic' },
  { type: 'textarea', label: '장문 텍스트', group: 'basic' },
  { type: 'number', label: '숫자', group: 'basic' },
  { type: 'currency', label: '통화/금액', group: 'basic' },
  { type: 'date', label: '날짜', group: 'basic' },
  { type: 'dateRange', label: '기간(날짜범위)', group: 'basic' },
  { type: 'select', label: '드롭다운', group: 'basic' },
  { type: 'radio', label: '라디오', group: 'basic' },
  { type: 'checkboxes', label: '체크박스 그룹', group: 'basic' },
  { type: 'boolean', label: '체크박스(예/아니오)', group: 'basic' },
  { type: 'table', label: '동적 테이블', group: 'basic' },
  { type: 'heading', label: '제목', group: 'layout' },
  { type: 'divider', label: '구분선', group: 'layout' },
  { type: 'staticText', label: '안내문', group: 'layout' },
]

const DISPLAY_TYPES: BuilderComponentType[] = ['heading', 'divider', 'staticText']
export function isDisplayType(type: BuilderComponentType): boolean {
  return DISPLAY_TYPES.includes(type)
}

const LABEL_BY_TYPE: Record<BuilderComponentType, string> = Object.fromEntries(
  BUILDER_PALETTE.map((p) => [p.type, p.label]),
) as Record<BuilderComponentType, string>

/* ─── 인스턴스 생성 / 키 ─── */

const KEY_PREFIX: Partial<Record<BuilderComponentType, string>> = {
  heading: 'heading',
  divider: 'divider',
  staticText: 'note',
}

/** 유일한 필드 키 생성 (field_1, field_2 …). */
export function generateKey(type: BuilderComponentType, existingKeys: string[]): string {
  const base = KEY_PREFIX[type] ?? 'field'
  let n = 1
  let key = `${base}_${n}`
  const set = new Set(existingKeys)
  while (set.has(key)) {
    n += 1
    key = `${base}_${n}`
  }
  return key
}

/** 키 입력 정규화 (식별자 규칙: 영문/숫자/밑줄, 숫자 시작 금지). */
export function sanitizeKey(raw: string): string {
  const cleaned = raw.replace(/[^A-Za-z0-9_]/g, '').replace(/^[0-9]+/, '')
  return cleaned
}

export function createInstance(
  type: BuilderComponentType,
  existingKeys: string[],
): BuilderComponentInstance {
  const key = generateKey(type, existingKeys)
  const label = LABEL_BY_TYPE[type]
  const props: Record<string, unknown> = {}
  if (type === 'select' || type === 'radio' || type === 'checkboxes') {
    props.options = ['옵션1', '옵션2']
  }
  if (type === 'currency') props.currencyCode = '원'
  if (type === 'table') {
    props.columns = [
      { key: 'item', title: '항목', type: 'string' },
      { key: 'amount', title: '금액', type: 'number' },
    ]
    props.sumColumn = 'amount'
  }
  if (type === 'heading') props.text = '제목'
  if (type === 'staticText') props.text = '안내 문구를 입력하세요.'
  return { id: `c_${Math.random().toString(36).slice(2, 9)}`, type, key, label, props }
}

/** 중복된 필드 키 목록 반환(빈 배열이면 유일). */
export function findDuplicateKeys(components: BuilderComponentInstance[]): string[] {
  const seen = new Set<string>()
  const dups = new Set<string>()
  for (const c of components) {
    if (seen.has(c.key)) dups.add(c.key)
    seen.add(c.key)
  }
  return [...dups]
}

/* ─── 컴포넌트 → schema/uiSchema ─── */

interface TableColumnDef {
  key: string
  title: string
  type: string
}

/**
 * placeholder는 타입 분기 뒤에 얹는다. textarea(rows)·currency(currencyCode)처럼
 * ui:options를 통째로 만들어 내는 분기가 있어, 분기 전에 넣으면 덮여 사라진다.
 */
function withPlaceholder(ui: UiSchema | undefined, placeholder: string | undefined): UiSchema | undefined {
  if (!placeholder) return ui
  const next: UiSchema = { ...(ui ?? {}) }
  next['ui:options'] = { ...(next['ui:options'] ?? {}), placeholder }
  return next
}

function componentToSchema(c: BuilderComponentInstance): { schema: RJSFSchema; ui?: UiSchema } {
  const { schema, ui } = componentToBaseSchema(c)
  return { schema, ui: withPlaceholder(ui, (c.props?.placeholder as string) || undefined) }
}

function componentToBaseSchema(c: BuilderComponentInstance): { schema: RJSFSchema; ui?: UiSchema } {
  const title = c.label
  const description = (c.props?.description as string) || undefined
  const ui: UiSchema = {}

  switch (c.type) {
    case 'textarea':
      return {
        schema: { type: 'string', title, description },
        ui: { 'ui:widget': 'textarea', 'ui:options': { rows: (c.props?.rows as number) ?? 4 } },
      }
    case 'number':
      return {
        schema: {
          type: 'number',
          title,
          description,
          ...(c.props?.minimum != null ? { minimum: c.props.minimum as number } : {}),
          ...(c.props?.maximum != null ? { maximum: c.props.maximum as number } : {}),
        },
        ui,
      }
    case 'currency':
      return {
        schema: { type: 'number', title, description, minimum: 0 },
        ui: { 'ui:widget': 'currency', 'ui:options': { currencyCode: (c.props?.currencyCode as string) ?? '원' } },
      }
    case 'date':
      return { schema: { type: 'string', format: 'date', title, description }, ui }
    case 'dateRange':
      return {
        schema: {
          type: 'object',
          title,
          description,
          properties: {
            start: { type: 'string', format: 'date', title: '시작일' },
            end: { type: 'string', format: 'date', title: '종료일' },
          },
        },
        ui: { 'ui:field': 'dateRange' },
      }
    case 'select':
      return { schema: { type: 'string', title, description, enum: (c.props?.options as string[]) ?? [] }, ui }
    case 'radio':
      return {
        schema: { type: 'string', title, description, enum: (c.props?.options as string[]) ?? [] },
        ui: { 'ui:widget': 'radio' },
      }
    case 'checkboxes':
      return {
        schema: {
          type: 'array',
          title,
          description,
          uniqueItems: true,
          items: { type: 'string', enum: (c.props?.options as string[]) ?? [] },
        },
        ui,
      }
    case 'boolean':
      return { schema: { type: 'boolean', title, description }, ui }
    case 'table': {
      const columns = (c.props?.columns as TableColumnDef[]) ?? []
      const properties: Record<string, RJSFSchema> = {}
      for (const col of columns) {
        properties[col.key] =
          col.type === 'number'
            ? { type: 'number', title: col.title }
            : col.type === 'date'
              ? { type: 'string', format: 'date', title: col.title }
              : { type: 'string', title: col.title }
      }
      return {
        schema: { type: 'array', title, description, items: { type: 'object', properties } },
        ui: { 'ui:field': 'table', 'ui:options': { sumColumn: (c.props?.sumColumn as string) || undefined } },
      }
    }
    case 'heading':
      return {
        schema: { type: 'null', title },
        ui: { 'ui:field': 'heading', 'ui:options': { text: (c.props?.text as string) ?? '' } },
      }
    case 'divider':
      return { schema: { type: 'null' }, ui: { 'ui:field': 'divider' } }
    case 'staticText':
      return {
        schema: { type: 'null', title },
        ui: { 'ui:field': 'staticText', 'ui:options': { text: (c.props?.text as string) ?? '' } },
      }
    case 'text':
    default:
      return { schema: { type: 'string', title, description }, ui }
  }
}

/** 캔버스 컴포넌트 → FormSchemaDefinition. version은 호출부(저장 시 +1)에서 결정. */
export function componentsToDefinition(
  components: BuilderComponentInstance[],
  version: number,
): FormSchemaDefinition {
  const properties: Record<string, RJSFSchema> = {}
  const required: string[] = []
  const uiSchema: UiSchema = { 'ui:order': components.map((c) => c.key) }

  for (const c of components) {
    const { schema, ui } = componentToSchema(c)
    properties[c.key] = schema
    if (ui && Object.keys(ui).length > 0) uiSchema[c.key] = ui
    if (c.props?.required && !isDisplayType(c.type)) required.push(c.key)
  }

  const schema: RJSFSchema = { type: 'object', properties }
  if (required.length > 0) schema.required = required

  return {
    version,
    engineVersion: FORM_ENGINE_VERSION,
    schema,
    uiSchema,
    meta: { components, updatedAt: new Date().toISOString() },
  }
}

/** FormSchemaDefinition → 캔버스 컴포넌트. meta.components 우선, 없으면 schema 기반 best-effort. */
export function definitionToComponents(def: FormSchemaDefinition): BuilderComponentInstance[] {
  if (def.meta?.components && def.meta.components.length > 0) {
    return def.meta.components
  }
  // best-effort fallback (레거시/외부 정의)
  const props = (def.schema.properties ?? {}) as Record<string, RJSFSchema>
  const order = (def.uiSchema['ui:order'] as string[] | undefined) ?? Object.keys(props)
  const out: BuilderComponentInstance[] = []
  for (const key of order) {
    if (key === '*') continue
    const s = props[key]
    if (!s) continue
    const ui = (def.uiSchema[key] ?? {}) as UiSchema
    const type = inferType(s, ui)
    out.push({
      id: `c_${key}`,
      type,
      key,
      label: s.title ?? key,
      props: { required: Array.isArray(def.schema.required) && def.schema.required.includes(key) },
    })
  }
  return out
}

function inferType(schema: RJSFSchema, ui: UiSchema): BuilderComponentType {
  const field = ui['ui:field'] as string | undefined
  if (field === 'dateRange') return 'dateRange'
  if (field === 'table') return 'table'
  if (field === 'heading') return 'heading'
  if (field === 'divider') return 'divider'
  if (field === 'staticText') return 'staticText'
  const widget = ui['ui:widget'] as string | undefined
  if (widget === 'currency') return 'currency'
  if (widget === 'radio') return 'radio'
  if (widget === 'textarea') return 'textarea'
  if (schema.type === 'boolean') return 'boolean'
  if (schema.type === 'array') return 'checkboxes'
  if (schema.type === 'number' || schema.type === 'integer') return 'number'
  if (typeof schema.enum !== 'undefined') return 'select'
  if (schema.format === 'date') return 'date'
  return 'text'
}
