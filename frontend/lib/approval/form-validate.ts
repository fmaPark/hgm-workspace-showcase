/**
 * 전자결재 양식 데이터 검증 (AJV / @rjsf/validator-ajv8)
 *
 * 플랜 §2.4: 프론트 1차 검증(DRF-05). 렌더러의 inline 에러와 동일한 AJV 엔진을 공유한다.
 * 상신 시 호출하여 본문 필수/타입/제약 위반을 1차로 거른다(백엔드 2차 검증은 계약상 위임).
 */

import validator from '@rjsf/validator-ajv8'
import type { RJSFValidationError } from '@rjsf/utils'

import type { FormSchemaDefinition } from '@/lib/approval/form-schema-types'

/** 본문 formData를 정의 schema로 검증. 위반 목록 반환(빈 배열이면 통과). */
export function validateFormData(
  definition: FormSchemaDefinition,
  formData: unknown,
): RJSFValidationError[] {
  const { errors } = validator.validateFormData(formData ?? {}, definition.schema)
  return errors
}

/** 통과 여부만 필요할 때. */
export function isFormDataValid(definition: FormSchemaDefinition, formData: unknown): boolean {
  return validateFormData(definition, formData).length === 0
}
