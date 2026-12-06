import type { Department, Position } from '@/lib/api/types'
import type { ApprovalLineTemplateApprover } from '@/lib/approval-admin-types'

export interface ApproverRoleOption {
  id: string
  label: string
  position: string
  positionId: number
  departmentId?: number
  department: string
  relative: boolean
}

export function approverRoleLabel(position: string, department?: string): string {
  if (department) {
    return position === '본부장' && department.endsWith('본부')
      ? `${department}장`
      : `${department} ${position}`
  }
  return position === '팀장' || position === '본부장' ? `기안자의 ${position}` : position
}

/** 이름이 아닌 부서/직책 ID를 저장해 담당자가 바뀌어도 같은 역할을 가리킨다. */
export function buildApproverRoleOptions(
  departments: readonly Department[],
  positions: readonly Position[],
): ApproverRoleOption[] {
  const positionByName = new Map(positions.map((position) => [position.name, position]))
  const options: ApproverRoleOption[] = []
  for (const name of ['팀장', '본부장', '회장', '부회장']) {
    const position = positionByName.get(name)
    if (!position) continue
    const relative = name === '팀장' || name === '본부장'
    options.push({
      id: `role-${position.id}`,
      label: approverRoleLabel(name),
      position: name,
      positionId: position.id,
      department: relative ? '상신 시점 결정' : '임원',
      relative,
    })
  }

  const headPosition = positionByName.get('본부장')
  if (!headPosition) return options

  const headquarters = departments
    .filter((department) => department.type === 'HEADQUARTERS')
    .sort((a, b) => a.order_index - b.order_index || a.name.localeCompare(b.name, 'ko') || a.id - b.id)
  for (const department of headquarters) {
    options.push({
      id: `role-${headPosition.id}-department-${department.id}`,
      label: approverRoleLabel(headPosition.name, department.name),
      position: headPosition.name,
      positionId: headPosition.id,
      departmentId: department.id,
      department: department.name,
      relative: false,
    })
  }
  return options
}

type ApproverTarget = Pick<ApprovalLineTemplateApprover, 'id' | 'positionId' | 'departmentId'>

/** 저장 후 step ID가 달라져도 같은 결재 대상은 중복으로 추가하지 않는다. */
export function sameApproverTarget(a: ApproverTarget, b: ApproverTarget): boolean {
  const aIsRole = a.positionId != null || a.departmentId != null
  const bIsRole = b.positionId != null || b.departmentId != null
  if (aIsRole !== bIsRole) return false
  if (!aIsRole) return a.id === b.id
  return a.positionId === b.positionId && a.departmentId === b.departmentId
}
