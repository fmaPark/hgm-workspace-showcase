'use client'

/**
 * 전자결재 커스텀 필드 (플랜 §2.5, §1.4) — 날짜범위 / 동적 테이블(자동합계) / 표시 전용(제목·구분선·안내문)
 *
 * ui:field 로 지정해 사용한다. 커스텀 필드는 SchemaField를 대체하므로 라벨을 직접 렌더한다.
 * formData 값 변경 시 onChange(value, fieldPathId.path) 시그니처를 따른다(v6).
 */

import { getUiOptions, type FieldProps, type RJSFSchema } from '@rjsf/utils'

import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Plus, Trash2 } from 'lucide-react'
import { useFormMode } from '@/lib/approval/form-mode'

const numberFormat = new Intl.NumberFormat('ko-KR')

function FieldLabel({ id, title, required }: { id?: string; title?: string; required?: boolean }) {
  if (!title) return null
  return (
    <Label htmlFor={id}>
      {title}
      {required ? <span className="text-destructive"> *</span> : null}
    </Label>
  )
}

/* ─── 날짜 범위 (object: {start, end}) ─── */

interface DateRange {
  start?: string
  end?: string
}

export function DateRangeField(props: FieldProps) {
  const { formData, schema, onChange, fieldPathId, disabled, readonly, required } = props
  const mode = useFormMode()
  const value = (formData ?? {}) as DateRange
  const title = schema.title

  if (mode === 'read') {
    return (
      <div className="space-y-1.5">
        <FieldLabel title={title} required={required} />
        <div className="min-h-9 py-1.5 text-sm" data-slot="read-value">
          {value.start || value.end ? `${value.start ?? '…'} ~ ${value.end ?? '…'}` : '-'}
        </div>
      </div>
    )
  }

  const update = (patch: DateRange) => onChange({ ...value, ...patch }, fieldPathId.path)

  return (
    <div className="space-y-1.5">
      <FieldLabel id={fieldPathId.$id} title={title} required={required} />
      <div className="flex items-center gap-2">
        <Input
          id={fieldPathId.$id}
          type="date"
          value={value.start ?? ''}
          disabled={disabled || readonly}
          onChange={(e) => update({ start: e.target.value })}
        />
        <span className="text-muted-foreground">~</span>
        <Input
          type="date"
          value={value.end ?? ''}
          disabled={disabled || readonly}
          onChange={(e) => update({ end: e.target.value })}
        />
      </div>
    </div>
  )
}

/* ─── 동적 테이블 (array<object>) + 자동합계 ─── */

interface TableColumn {
  key: string
  title: string
  type: string
  format?: string
}

function getColumns(schema: RJSFSchema): TableColumn[] {
  const items = schema.items as RJSFSchema | undefined
  const props = items && typeof items === 'object' ? items.properties : undefined
  if (!props) return []
  return Object.entries(props).map(([key, raw]) => {
    const col = raw as RJSFSchema
    return { key, title: col.title ?? key, type: String(col.type ?? 'string'), format: col.format }
  })
}

export function TableField(props: FieldProps) {
  const { formData, schema, uiSchema, onChange, fieldPathId, disabled, readonly, required } = props
  const mode = useFormMode()
  const options = getUiOptions(uiSchema)
  const sumColumn = options.sumColumn as string | undefined
  const columns = getColumns(schema)
  const rows: Record<string, unknown>[] = Array.isArray(formData) ? formData : []
  const title = schema.title
  const readOnly = mode === 'read' || readonly || disabled

  const sum =
    sumColumn != null
      ? rows.reduce((acc, r) => acc + (Number(r?.[sumColumn]) || 0), 0)
      : undefined

  const emit = (next: Record<string, unknown>[]) => onChange(next, fieldPathId.path)
  const addRow = () => emit([...rows, {}])
  const removeRow = (i: number) => emit(rows.filter((_, idx) => idx !== i))
  const setCell = (i: number, key: string, val: unknown) =>
    emit(rows.map((r, idx) => (idx === i ? { ...r, [key]: val } : r)))

  const inputType = (col: TableColumn) =>
    col.type === 'number' || col.type === 'integer' ? 'number' : col.format === 'date' ? 'date' : 'text'

  return (
    <div className="space-y-1.5">
      <FieldLabel title={title} required={required} />
      <div className="overflow-x-auto rounded-md border border-border">
        <table className="w-full text-sm">
          <thead className="bg-muted/50">
            <tr>
              {columns.map((c) => (
                <th key={c.key} className="px-3 py-2 text-left font-medium">
                  {c.title}
                </th>
              ))}
              {!readOnly && <th className="w-10 px-2 py-2" />}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td
                  colSpan={columns.length + (readOnly ? 0 : 1)}
                  className="text-muted-foreground px-3 py-4 text-center"
                >
                  행이 없습니다
                </td>
              </tr>
            ) : (
              rows.map((row, i) => (
                <tr key={i} className="border-t border-border">
                  {columns.map((c) => (
                    <td key={c.key} className="px-2 py-1.5">
                      {readOnly ? (
                        <span data-slot="read-value">
                          {c.type === 'number' || c.type === 'integer'
                            ? row?.[c.key] != null
                              ? numberFormat.format(Number(row[c.key]))
                              : '-'
                            : (row?.[c.key] as string) || '-'}
                        </span>
                      ) : (
                        <Input
                          type={inputType(c)}
                          className="h-8"
                          value={(row?.[c.key] as string | number | undefined) ?? ''}
                          onChange={(e) =>
                            setCell(
                              i,
                              c.key,
                              inputType(c) === 'number'
                                ? e.target.value === ''
                                  ? undefined
                                  : Number(e.target.value)
                                : e.target.value,
                            )
                          }
                        />
                      )}
                    </td>
                  ))}
                  {!readOnly && (
                    <td className="px-2 py-1.5 text-center">
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="size-7"
                        onClick={() => removeRow(i)}
                        aria-label={`${i + 1}행 삭제`}
                      >
                        <Trash2 className="size-4" />
                      </Button>
                    </td>
                  )}
                </tr>
              ))
            )}
          </tbody>
          {sum != null && (
            <tfoot className="border-t border-border bg-muted/30">
              <tr>
                {columns.map((c, idx) => (
                  <td key={c.key} className="px-3 py-2 font-medium">
                    {c.key === sumColumn
                      ? `합계: ${numberFormat.format(sum)}`
                      : idx === 0 && c.key !== sumColumn
                        ? '합계'
                        : ''}
                  </td>
                ))}
                {!readOnly && <td />}
              </tr>
            </tfoot>
          )}
        </table>
      </div>
      {!readOnly && (
        <Button type="button" variant="outline" size="sm" className="gap-1" onClick={addRow}>
          <Plus className="size-4" />행 추가
        </Button>
      )}
    </div>
  )
}

/* ─── 표시 전용 필드 (데이터 없음) ─── */

export function HeadingField(props: FieldProps) {
  const options = getUiOptions(props.uiSchema)
  const text = (options.text as string) ?? props.schema.title ?? ''
  return <h3 className="text-foreground border-b border-border pb-1 text-base font-semibold">{text}</h3>
}

export function DividerField() {
  return <Separator className="my-2" />
}

export function StaticTextField(props: FieldProps) {
  const options = getUiOptions(props.uiSchema)
  const text = (options.text as string) ?? props.schema.description ?? ''
  return <p className={cn('text-muted-foreground whitespace-pre-wrap text-sm')}>{text}</p>
}
