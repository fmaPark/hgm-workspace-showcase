'use client'

/**
 * 전자결재 커스텀 위젯 (플랜 §2.5) — 통화/금액
 * 렌더러·빌더 미리보기가 공유하는 단일 레지스트리에 합쳐진다(form-widgets.tsx).
 */

import { ariaDescribedByIds, type WidgetProps } from '@rjsf/utils'

import { Input } from '@/components/ui/input'
import { useFormMode } from '@/lib/approval/form-mode'

/* ─── 통화/금액 ─── */

const numberFormat = new Intl.NumberFormat('ko-KR')

export function CurrencyWidget(props: WidgetProps) {
  const { id, value, disabled, readonly, onChange, onBlur, onFocus, options, placeholder, required } =
    props
  const mode = useFormMode()
  const currencyCode = (options.currencyCode as string) || '원'
  const num = typeof value === 'number' ? value : value ? Number(value) : undefined

  if (mode === 'read') {
    return (
      <div className="min-h-9 py-1.5 text-sm" data-slot="read-value">
        {num != null && !Number.isNaN(num) ? `${numberFormat.format(num)} ${currencyCode}` : '-'}
      </div>
    )
  }

  // 입력은 숫자만 받되, 표시는 천단위 콤마
  const display = num != null && !Number.isNaN(num) ? numberFormat.format(num) : ''
  return (
    <div className="relative">
      <Input
        id={id}
        inputMode="numeric"
        readOnly={readonly}
        disabled={disabled}
        required={required}
        placeholder={placeholder ?? '0'}
        value={display}
        className="pr-10 text-right"
        onChange={(e) => {
          const digits = e.target.value.replace(/[^0-9]/g, '')
          onChange(digits === '' ? options.emptyValue : Number(digits))
        }}
        onBlur={({ target }) => onBlur(id, target.value)}
        onFocus={({ target }) => onFocus(id, target.value)}
        aria-describedby={ariaDescribedByIds(id)}
      />
      <span className="text-muted-foreground pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-sm">
        {currencyCode}
      </span>
    </div>
  )
}
