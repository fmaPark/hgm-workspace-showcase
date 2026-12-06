'use client'

/**
 * 전자결재 RJSF 양식 렌더러 (작성/읽기 공용)
 *
 * 플랜 §2.4:
 * - @rjsf/core + @rjsf/validator-ajv8 + shadcn 테마(lib/approval/form-widgets)를 래핑.
 * - mode='edit' 작성 입력 / mode='read' 읽기 전용(상신·완료·처리 상세 모달에서 사용).
 * - children을 넘기면 RJSF 기본 제출 버튼이 렌더되지 않으므로, 호출부가 자체 액션 버튼을 둔다.
 */

import { useMemo, type ReactNode } from 'react'
import { withTheme, type IChangeEvent } from '@rjsf/core'
import type { ErrorSchema } from '@rjsf/utils'
import validator from '@rjsf/validator-ajv8'

import { formFields, formTemplates, formWidgets } from '@/lib/approval/form-widgets'
import { FormModeContext } from '@/lib/approval/form-mode'
import {
  withComponentPlaceholders,
  type FormRenderMode,
  type FormSchemaDefinition,
} from '@/lib/approval/form-schema-types'

const ThemedForm = withTheme({ fields: formFields, widgets: formWidgets, templates: formTemplates })

export interface ApprovalFormRendererProps {
  /** 렌더할 양식 정의. 읽기 화면에서는 기안의 form_snapshot으로 만든 정의를 넘긴다(플랜 §2.3). */
  definition: FormSchemaDefinition
  /** RJSF formData (기안 본문 값) */
  formData?: unknown
  mode?: FormRenderMode
  onChange?: (formData: unknown) => void
  onSubmit?: (formData: unknown) => void
  /** 폼 하단 액션 영역(임시저장/상신 등). 지정 시 기본 제출 버튼 비표시. */
  children?: ReactNode
  className?: string
  disabled?: boolean
  /** true면 입력 즉시 AJV 검증/인라인 에러 표시 (상신 실패 후 활성화, DRF-05). */
  liveValidate?: boolean
  /**
   * 서버 검증 결과를 필드별 인라인 오류로 합쳐서 보여준다.
   * AJV는 formData가 바뀌어야 다시 돌기 때문에, 첫 제출 직후에도 오류를 보이려면 이 경로가 필요하다.
   */
  extraErrors?: ErrorSchema
  /** id 충돌 방지용 prefix (한 화면에 여러 폼이 있을 때) */
  idPrefix?: string
}

export function ApprovalFormRenderer({
  definition,
  formData,
  mode = 'edit',
  onChange,
  onSubmit,
  children,
  className,
  disabled,
  liveValidate = false,
  extraErrors,
  idPrefix = 'apv',
}: ApprovalFormRendererProps) {
  const readOnly = mode === 'read'
  const rendered = useMemo(() => withComponentPlaceholders(definition), [definition])
  return (
    <FormModeContext.Provider value={mode}>
      <ThemedForm
        idPrefix={idPrefix}
        schema={rendered.schema}
        uiSchema={rendered.uiSchema}
        formData={formData}
        validator={validator}
        readonly={readOnly || disabled}
        disabled={disabled}
        liveValidate={!readOnly && liveValidate}
        extraErrors={readOnly ? undefined : extraErrors}
        showErrorList={false}
        noHtml5Validate
        className={className}
        onChange={(e: IChangeEvent) => onChange?.(e.formData)}
        onSubmit={(e: IChangeEvent) => onSubmit?.(e.formData)}
      >
        {/* 읽기 모드는 빈 fragment로 제출 버튼 억제. 편집 모드는 호출부 children(없으면 기본 버튼). */}
        {readOnly ? <></> : children}
      </ThemedForm>
    </FormModeContext.Provider>
  )
}

export default ApprovalFormRenderer
