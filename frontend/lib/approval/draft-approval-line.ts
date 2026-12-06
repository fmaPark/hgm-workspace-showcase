import type { Approver } from '@/components/approval-line-editor'
import type {
  ApprovalLineTemplateDTO,
  ApprovalLineTemplateStepDTO,
  ApprovalRequestDTO,
  ApprovalRequestStepCreateDTO,
} from '@/lib/api/approval-dto'
import { dtoStepToApprover, lineStepsToSubmitSteps, type PersonRef } from '@/lib/approval/api-adapters'

type UserDirectory = Record<string, PersonRef>

export interface DraftApprovalLine {
  approvers: Approver[]
  steps: ApprovalRequestStepCreateDTO[]
}

function templateApprovers(
  steps: ApprovalLineTemplateStepDTO[],
  viewerIds: number[],
  users: UserDirectory,
): Approver[] {
  const approvers = [...steps].sort((a, b) => a.step_order - b.step_order).map((step) => {
    const info = step.display_info
    const person = step.approver_user_id != null ? users[String(step.approver_user_id)] : undefined
    return {
      id: step.approver_user_id != null ? String(step.approver_user_id) : `step-${step.id}`,
      name: info?.name ?? person?.name ?? (step.approver_user_id != null
        ? `결재자 #${step.approver_user_id}`
        : step.approver_position_id != null
          ? `(직책 #${step.approver_position_id})`
          : step.approver_department_id != null
            ? `(부서 #${step.approver_department_id})`
            : '미지정'),
      position: info?.position ?? person?.position ?? '',
      department: info?.department ?? person?.department ?? '',
      type: 'approver' as const,
      isRequired: step.is_required,
      sourceStepId: `template-${step.id}`,
      order: step.step_order,
    }
  })
  const viewers = viewerIds.map((id, index) => ({
    id: String(id),
    name: users[String(id)]?.name ?? `공람자 #${id}`,
    position: users[String(id)]?.position ?? '',
    department: users[String(id)]?.department ?? '',
    type: 'cc' as const,
    order: approvers.length + index + 1,
  }))
  return [...approvers, ...viewers]
}

function snapshotSteps(request: ApprovalRequestDTO): ApprovalLineTemplateStepDTO[] | null {
  const snapshot = request.line_snapshot
  if (!snapshot || snapshot.id !== request.line_template_id || !Array.isArray(snapshot.steps)) return null
  const steps: ApprovalLineTemplateStepDTO[] = []
  for (const value of snapshot.steps) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return null
    const step = value as Record<string, unknown>
    if (typeof step.id !== 'number' || typeof step.step_order !== 'number'
      || step.line_template_id !== request.line_template_id
      || (step.step_type !== 'APPROVAL' && step.step_type !== 'AGREEMENT')) return null
    steps.push({
      id: step.id,
      line_template_id: step.line_template_id as number,
      step_order: step.step_order,
      step_type: step.step_type,
      approver_user_id: typeof step.approver_user_id === 'number' ? step.approver_user_id
        : step.approver_user_id === null ? null : undefined,
      approver_department_id: typeof step.approver_department_id === 'number' ? step.approver_department_id : null,
      approver_position_id: typeof step.approver_position_id === 'number' ? step.approver_position_id : null,
      is_required: step.is_required === true,
    })
  }
  return steps.length > 0 ? steps : null
}

function requestParticipants(request: ApprovalRequestDTO, users: UserDirectory, offset: number): Approver[] {
  return [
    ...request.viewers.map((viewer) => ({ id: viewer.viewer_id, type: 'cc' as const, label: '공람자' })),
    ...request.collaborators.map((collaborator) => ({ id: collaborator.collaborator_id, type: 'collaborator' as const, label: '협조자' })),
  ].map(({ id, type, label }, index) => ({
    id: String(id),
    name: users[String(id)]?.name ?? `${label} #${id}`,
    position: users[String(id)]?.position ?? '',
    department: users[String(id)]?.department ?? '',
    type,
    order: offset + index + 1,
  }))
}

export function getDraftApprovalLine(
  request: ApprovalRequestDTO | undefined,
  currentTemplate: ApprovalLineTemplateDTO | null | undefined,
  users: UserDirectory = {},
): DraftApprovalLine | null {
  if (request?.steps.length) {
    const savedSteps = [...request.steps].sort((a, b) => a.step_order - b.step_order)
    const snapshot = snapshotSteps(request)
    const snapshotById = new Map(snapshot?.map((step) => [step.id, step]))
    const steps = savedSteps.map((step): ApprovalRequestStepCreateDTO => {
      const templateStep = step.line_template_step_id != null ? snapshotById.get(step.line_template_step_id) : undefined
      const isDynamic = templateStep?.approver_user_id === null
      return {
        step_order: step.step_order,
        step_type: step.step_type,
        // 동적 단계는 원 템플릿 참조로 현재 조직에서 다시 계산한다.
        approver_id: isDynamic ? null : step.approver_id,
        line_template_step_id: step.line_template_step_id,
        approver_assignment_id: isDynamic ? null : step.approver_assignment_id,
        approver_snapshot: isDynamic ? null : step.approver_snapshot,
      }
    })
    const approvers = savedSteps.map((step, index): Approver => {
      const display = dtoStepToApprover(step, { userById: users })
      const submitStep = steps[index]
      return {
        // 편집 후에도 동적 단계를 특정 사용자로 고정하지 않도록 식별자를 유지한다.
        id: submitStep.approver_id != null ? String(submitStep.approver_id)
          : step.line_template_step_id != null ? `step-${step.line_template_step_id}` : `missing-${step.id}`,
        name: display.name,
        position: display.position ?? '',
        department: display.department ?? '',
        type: 'approver',
        order: step.step_order,
        isRequired: step.line_template_step_id != null ? snapshotById.get(step.line_template_step_id)?.is_required ?? false : false,
      }
    })
    return {
      approvers: [...approvers, ...requestParticipants(request, users, approvers.length)],
      // 이전 주기의 처리 상태·대결 정보는 복사하지 않는다.
      steps,
    }
  }
  // 미지정으로 생성한 기안에는 나중에 양식에 연결된 결재선을 자동 적용하지 않는다.
  if (request && request.line_template_id == null) {
    return { approvers: requestParticipants(request, users, 0), steps: [] }
  }
  // 미상신 초안도 생성 당시의 결재선에 속한 단계만 사용한다.
  if (request && currentTemplate?.id !== request.line_template_id) {
    const steps = snapshotSteps(request)
    if (!steps) return null
    const approvers = templateApprovers(steps, [], users)
    return {
      approvers: [...approvers, ...requestParticipants(request, users, approvers.length)],
      steps: lineStepsToSubmitSteps(steps),
    }
  }
  if (currentTemplate === null) return { approvers: [], steps: [] }
  if (!currentTemplate) return null
  return {
    approvers: templateApprovers(currentTemplate.steps, currentTemplate.viewer_ids, users),
    steps: lineStepsToSubmitSteps(currentTemplate.steps),
  }
}
