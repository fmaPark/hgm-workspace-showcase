'use client'

/**
 * 전자결재 RJSF 공용 위젯/템플릿 레지스트리 (shadcn/ui 기반 자체 테마)
 *
 * 플랜 §2.4~2.5:
 * - 프로젝트 규칙(shadcn/ui 외 UI 라이브러리 추가 금지)을 지키기 위해 @rjsf/mui 등 외부 테마를
 *   쓰지 않고, @rjsf/core 위에 shadcn/ui 프리미티브로 위젯/템플릿을 직접 구성한다.
 * - 이 레지스트리(formWidgets / formTemplates)는 **렌더러와 빌더 미리보기가 동일하게 공유**한다.
 * - 읽기 전용(mode='read')은 FormModeContext로 내려 위젯이 값 표시 모드로 분기한다.
 */

import {
  ariaDescribedByIds,
  deepEquals,
  errorId,
  getInputProps,
  optionId,
  type BaseInputTemplateProps,
  type DescriptionFieldProps,
  type FieldErrorProps,
  type FieldHelpProps,
  type FieldTemplateProps,
  type ObjectFieldTemplateProps,
  type RegistryFieldsType,
  type RegistryWidgetsType,
  type TemplatesType,
  type WidgetProps,
} from '@rjsf/utils'
import { AlertCircle } from 'lucide-react'

import { cn } from '@/lib/utils'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Label } from '@/components/ui/label'
import { Checkbox } from '@/components/ui/checkbox'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useFormMode } from '@/lib/approval/form-mode'
import { CurrencyWidget } from '@/lib/approval/custom-widgets'
import {
  DateRangeField,
  DividerField,
  HeadingField,
  StaticTextField,
  TableField,
} from '@/lib/approval/custom-fields'

// 하위호환: 기존 import 경로 유지
export { FormModeContext, useFormMode } from '@/lib/approval/form-mode'

/** 읽기 전용 값 표시 */
function ReadValue({ value, multiline }: { value: unknown; multiline?: boolean }) {
  const isEmpty = value === undefined || value === null || value === ''
  return (
    <div
      className={cn(
        'min-h-9 break-words rounded-md border border-transparent px-0 py-1.5 text-sm',
        isEmpty && 'text-muted-foreground',
        multiline && 'whitespace-pre-wrap',
      )}
      data-slot="read-value"
    >
      {isEmpty ? '-' : String(value)}
    </div>
  )
}

/* ─── 기본 입력 (text/number/date/email/... — getInputProps의 type으로 분기) ─── */

function BaseInputTemplate(props: BaseInputTemplateProps) {
  const {
    id,
    value,
    readonly,
    disabled,
    autofocus,
    onBlur,
    onFocus,
    onChange,
    options,
    schema,
    type,
    placeholder,
    required,
    htmlName,
  } = props
  const mode = useFormMode()
  const inputProps = getInputProps(schema, type, options)
  const inputValue =
    inputProps.type === 'number' || inputProps.type === 'integer'
      ? value || value === 0
        ? value
        : ''
      : value == null
        ? ''
        : value

  if (mode === 'read') {
    return <ReadValue value={inputValue} />
  }

  return (
    <Input
      id={id}
      name={htmlName || id}
      readOnly={readonly}
      disabled={disabled}
      autoFocus={autofocus}
      required={required}
      placeholder={placeholder}
      value={inputValue}
      {...inputProps}
      onChange={({ target: { value: v } }) => onChange(v === '' ? options.emptyValue : v)}
      onBlur={({ target }) => onBlur(id, target && target.value)}
      onFocus={({ target }) => onFocus(id, target && target.value)}
      aria-describedby={ariaDescribedByIds(id)}
    />
  )
}

/* ─── 장문 텍스트 ─── */

function TextareaWidget(props: WidgetProps) {
  const { id, options = {}, placeholder, value, required, disabled, readonly, autofocus, onChange, onBlur, onFocus, htmlName } = props
  const mode = useFormMode()
  if (mode === 'read') {
    return <ReadValue value={value} multiline />
  }
  return (
    <Textarea
      id={id}
      name={htmlName || id}
      value={value ?? ''}
      placeholder={placeholder}
      required={required}
      disabled={disabled}
      readOnly={readonly}
      autoFocus={autofocus}
      rows={typeof options.rows === 'number' ? options.rows : undefined}
      onChange={({ target: { value: v } }) => onChange(v === '' ? options.emptyValue : v)}
      onBlur={({ target }) => onBlur(id, target && target.value)}
      onFocus={({ target }) => onFocus(id, target && target.value)}
      aria-describedby={ariaDescribedByIds(id)}
    />
  )
}

/* ─── 드롭다운 (단일 선택, Radix Select) ─── */

function SelectWidget(props: WidgetProps) {
  const { id, options, value, disabled, readonly, multiple, onChange, placeholder } = props
  const mode = useFormMode()
  const enumOptions = options.enumOptions ?? []
  const enumDisabled = options.enumDisabled

  if (mode === 'read') {
    const sel = enumOptions.find((o) => deepEquals(o.value, value))
    return <ReadValue value={sel ? sel.label : value} />
  }

  // 다중 선택은 baseline에서 CheckboxesWidget을 쓴다. ui:widget=select+array 예외만 native fallback.
  if (multiple) {
    const selected: unknown[] = Array.isArray(value) ? value : []
    return (
      <select
        id={id}
        multiple
        disabled={disabled || readonly}
        className="border-input w-full rounded-md border bg-transparent px-3 py-1.5 text-sm"
        value={enumOptions
          .map((o, i) => (selected.some((s) => deepEquals(s, o.value)) ? String(i) : ''))
          .filter(Boolean)}
        onChange={(e) =>
          onChange(
            Array.from(e.target.selectedOptions).map((o) => enumOptions[Number(o.value)]?.value),
          )
        }
      >
        {enumOptions.map((o, i) => (
          <option key={i} value={String(i)}>
            {String(o.label)}
          </option>
        ))}
      </select>
    )
  }

  const selectedIndex = enumOptions.findIndex((o) => deepEquals(o.value, value))
  return (
    <Select
      value={selectedIndex >= 0 ? String(selectedIndex) : undefined}
      disabled={disabled || readonly}
      onValueChange={(v) => onChange(enumOptions[Number(v)]?.value)}
    >
      <SelectTrigger id={id} className="w-full" aria-describedby={ariaDescribedByIds(id)}>
        <SelectValue placeholder={placeholder || '선택'} />
      </SelectTrigger>
      <SelectContent>
        {enumOptions.map((o, i) => (
          <SelectItem
            key={i}
            value={String(i)}
            disabled={Array.isArray(enumDisabled) && enumDisabled.includes(o.value)}
          >
            {String(o.label)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

/* ─── 불리언 체크박스 (edit: 라벨을 위젯이 직접 렌더, read: FieldTemplate이 라벨 렌더) ─── */

function CheckboxWidget(props: WidgetProps) {
  const { id, value, disabled, readonly, label, autofocus, onChange } = props
  const mode = useFormMode()
  const checked = typeof value === 'undefined' ? false : Boolean(value)
  if (mode === 'read') {
    return <ReadValue value={checked ? '예' : '아니오'} />
  }
  return (
    <div className="flex items-center gap-2">
      <Checkbox
        id={id}
        checked={checked}
        disabled={disabled || readonly}
        autoFocus={autofocus}
        onCheckedChange={(c) => onChange(c === true)}
        aria-describedby={ariaDescribedByIds(id)}
      />
      {label ? (
        <Label htmlFor={id} className="font-normal">
          {label}
        </Label>
      ) : null}
    </div>
  )
}

/* ─── 다중 체크박스 그룹 (array + enum) ─── */

function CheckboxesWidget(props: WidgetProps) {
  const { id, options, value, disabled, readonly, onChange } = props
  const mode = useFormMode()
  const enumOptions = options.enumOptions ?? []
  const enumDisabled = options.enumDisabled
  const selected: unknown[] = Array.isArray(value) ? value : []

  if (mode === 'read') {
    const labels = enumOptions
      .filter((o) => selected.some((s) => deepEquals(s, o.value)))
      .map((o) => o.label)
    return <ReadValue value={labels.join(', ')} />
  }

  const toggle = (optValue: unknown, checked: boolean) => {
    const next = checked
      ? [...selected, optValue]
      : selected.filter((s) => !deepEquals(s, optValue))
    onChange(next)
  }

  return (
    <div className={cn('flex gap-3', options.inline ? 'flex-row flex-wrap' : 'flex-col')}>
      {enumOptions.map((o, i) => {
        const itemId = optionId(id, i)
        const isChecked = selected.some((s) => deepEquals(s, o.value))
        return (
          <div key={i} className="flex items-center gap-2">
            <Checkbox
              id={itemId}
              checked={isChecked}
              disabled={
                disabled || readonly || (Array.isArray(enumDisabled) && enumDisabled.includes(o.value))
              }
              onCheckedChange={(c) => toggle(o.value, c === true)}
            />
            <Label htmlFor={itemId} className="font-normal">
              {String(o.label)}
            </Label>
          </div>
        )
      })}
    </div>
  )
}

/* ─── 라디오 그룹 ─── */

function RadioWidget(props: WidgetProps) {
  const { id, options, value, disabled, readonly, onChange } = props
  const mode = useFormMode()
  const enumOptions = options.enumOptions ?? []
  const enumDisabled = options.enumDisabled

  if (mode === 'read') {
    const sel = enumOptions.find((o) => deepEquals(o.value, value))
    return <ReadValue value={sel ? sel.label : value} />
  }

  const selectedIndex = enumOptions.findIndex((o) => deepEquals(o.value, value))
  return (
    <RadioGroup
      value={selectedIndex >= 0 ? String(selectedIndex) : undefined}
      disabled={disabled || readonly}
      onValueChange={(v) => onChange(enumOptions[Number(v)]?.value)}
      className={cn(options.inline ? 'flex flex-row gap-4' : 'flex flex-col gap-2')}
    >
      {enumOptions.map((o, i) => {
        const itemId = optionId(id, i)
        return (
          <div key={i} className="flex items-center gap-2">
            <RadioGroupItem
              value={String(i)}
              id={itemId}
              disabled={Array.isArray(enumDisabled) && enumDisabled.includes(o.value)}
            />
            <Label htmlFor={itemId} className="font-normal">
              {String(o.label)}
            </Label>
          </div>
        )
      })}
    </RadioGroup>
  )
}

/* ─── 필드 래퍼 (라벨 + 설명 + children + 에러/도움말) ─── */

function FieldTemplate(props: FieldTemplateProps) {
  const { id, label, children, errors, help, description, hidden, required, displayLabel, schema, rawErrors } = props
  const mode = useFormMode()
  if (hidden) {
    return <div className="hidden">{children}</div>
  }
  const suppressBooleanLabel = schema?.type === 'boolean' && mode !== 'read'
  const isBooleanReadLabel = schema?.type === 'boolean' && mode === 'read'
  // 입력 하단 한 줄은 안내문과 에러가 번갈아 쓴다. 둘을 동시에 띄우면 어느 쪽을 따라야 할지 모호해진다.
  const hasError = (rawErrors?.length ?? 0) > 0
  return (
    <div className="space-y-1.5" data-field={id}>
      {(displayLabel || isBooleanReadLabel) && !suppressBooleanLabel && label ? (
        <Label htmlFor={id}>
          {label}
          {required ? <span className="text-destructive"> *</span> : null}
        </Label>
      ) : null}
      {children}
      {hasError ? (
        errors
      ) : (
        <>
          {displayLabel && description ? description : null}
          {help}
        </>
      )}
    </div>
  )
}

/* ─── 필드 안내문 (입력 하단, 에러 발생 시 에러로 교체됨) ─── */

function DescriptionFieldTemplate(props: DescriptionFieldProps) {
  const { description, id } = props
  if (!description) {
    return null
  }
  return (
    <p id={id} className="text-muted-foreground text-xs leading-5">
      {description}
    </p>
  )
}

function FieldHelpTemplate(props: FieldHelpProps) {
  const { help, fieldPathId } = props
  if (!help) {
    return null
  }
  return (
    <p id={`${fieldPathId?.$id}__help`} className="text-muted-foreground text-xs leading-5">
      {help}
    </p>
  )
}

/* ─── 오브젝트(루트/그룹) 래퍼 ─── */

function ObjectFieldTemplate(props: ObjectFieldTemplateProps) {
  const { title, description, properties, fieldPathId } = props
  return (
    <div className="space-y-4" id={fieldPathId?.$id}>
      {title ? <div className="text-base font-semibold">{title}</div> : null}
      {description ? <div className="text-muted-foreground text-sm">{description}</div> : null}
      <div className="space-y-4">{properties.map((p) => p.content)}</div>
    </div>
  )
}

/* ─── 필드별 인라인 에러 (AJV 검증 결과, DRF-05) ─── */

function FieldErrorTemplate(props: FieldErrorProps) {
  const { errors = [], fieldPathId, uiSchema } = props
  const visible = errors.filter(Boolean)
  if (visible.length === 0) {
    return null
  }
  // 작성자가 ui:options.errorMessage로 한국어 문구를 적어두면 AJV 원문 대신 그 문구 하나만 보여준다.
  const authored = uiSchema?.['ui:options']?.errorMessage
  const messages = typeof authored === 'string' && authored ? [authored] : visible
  return (
    <ul id={errorId(fieldPathId)} className="space-y-0.5">
      {messages.map((error, i) => (
        <li key={i} className="text-destructive flex items-start gap-1 text-xs leading-5">
          <AlertCircle className="mt-0.5 size-3.5 shrink-0" />
          <span>{error}</span>
        </li>
      ))}
    </ul>
  )
}

/* ─── 레지스트리 (렌더러·빌더 공유) ─── */

export const formWidgets: RegistryWidgetsType = {
  // 기본 위젯 오버라이드 (shadcn)
  TextareaWidget,
  SelectWidget,
  CheckboxWidget,
  CheckboxesWidget,
  RadioWidget,
  // 커스텀 위젯 (ui:widget 키)
  currency: CurrencyWidget,
}

export const formFields: RegistryFieldsType = {
  // 커스텀 필드 (ui:field 키)
  dateRange: DateRangeField,
  table: TableField,
  heading: HeadingField,
  divider: DividerField,
  staticText: StaticTextField,
}

export const formTemplates: Partial<TemplatesType> = {
  BaseInputTemplate,
  DescriptionFieldTemplate,
  FieldTemplate,
  FieldErrorTemplate,
  FieldHelpTemplate,
  ObjectFieldTemplate,
}
