import { describe, expect, it } from 'vitest'

import type { Department, Position } from '@/lib/api/types'
import type { ApprovalLineTemplateStepDTO } from '@/lib/api/approval-dto'
import type { ApprovalLineTemplateApprover } from '@/lib/approval-admin-types'
import { buildApproverRoleOptions, sameApproverTarget } from '@/lib/approval/approver-roles'
import { dtoToLineTemplate, lineApproversToStepDtos, lineStepToApprover } from '@/lib/approval/api-adapters'

const positions: Position[] = [
  { id: 1, name: '회장', level: 1, is_manager: true },
  { id: 2, name: '부회장', level: 2, is_manager: true },
  { id: 3, name: '본부장', level: 3, is_manager: true },
  { id: 4, name: '팀장', level: 4, is_manager: true },
]

function department(id: number, name: string, type: Department['type'], order: number): Department {
  return {
    id, name, type, order_index: order, parent_id: null, depth: 0, manager_id: null,
    drive_folder_id: null, drive_permission_folder_id: null, asana_config: null, plane_config: null,
  }
}

const departments = [
  department(1, '회사', 'COMPANY', 0),
  department(12, '개발 본부', 'HEADQUARTERS', 2),
  department(11, '운영 본부', 'HEADQUARTERS', 1),
  department(21, '개발팀', 'TEAM', 1),
  department(31, '디자인', 'PART', 1),
]
const enrich = {
  positionNameById: Object.fromEntries(positions.map((p) => [p.id, p.name])),
  departmentNameById: Object.fromEntries(departments.map((d) => [d.id, d.name])),
}

function step(overrides: Partial<ApprovalLineTemplateStepDTO> = {}): ApprovalLineTemplateStepDTO {
  return {
    id: 100, line_template_id: 10, step_order: 1, step_type: 'APPROVAL',
    approver_user_id: null, approver_position_id: 3, approver_department_id: 11,
    is_required: true, ...overrides,
  }
}

describe('buildApproverRoleOptions', () => {
  it('본부만 조직 순서로 제공하고 개인 대신 본부와 본부장 직책을 지정한다', () => {
    const fixedHqs = buildApproverRoleOptions(departments, positions).filter((o) => o.departmentId != null)
    expect(fixedHqs.map(({ label, departmentId, positionId, relative }) => ({ label, departmentId, positionId, relative })))
      .toEqual([
        { label: '운영 본부장', departmentId: 11, positionId: 3, relative: false },
        { label: '개발 본부장', departmentId: 12, positionId: 3, relative: false },
      ])
    expect(departments.map((d) => d.id)).toEqual([1, 12, 11, 21, 31])
  })

  it('기안자 기준 팀장·본부장과 회장·부회장을 유지한다', () => {
    const options = buildApproverRoleOptions(departments, positions).filter((o) => o.departmentId == null)
    expect(options.map(({ label, relative }) => ({ label, relative }))).toEqual([
      { label: '기안자의 팀장', relative: true },
      { label: '기안자의 본부장', relative: true },
      { label: '회장', relative: false },
      { label: '부회장', relative: false },
    ])
  })

  it('직책이 없으면 해당 역할을 선택지에 포함하지 않는다', () => {
    expect(buildApproverRoleOptions(departments, [])).toEqual([])
    const options = buildApproverRoleOptions(departments, positions.filter((p) => p.name !== '본부장'))
    expect(options.some((o) => o.position === '본부장' || o.departmentId != null)).toBe(false)
    expect(options.map((o) => o.position)).toEqual(['팀장', '회장', '부회장'])
  })

  it('새 본부와 이름 변경을 반영하되 기존 역할의 ID는 유지한다', () => {
    const before = buildApproverRoleOptions(departments, positions).find((o) => o.departmentId === 11)!
    const after = buildApproverRoleOptions([
      department(11, '사업 본부', 'HEADQUARTERS', 1),
      department(13, '콘텐츠센터', 'HEADQUARTERS', 2),
    ], positions).filter((o) => o.departmentId != null)
    expect(after.map((o) => o.label)).toEqual(['사업 본부장', '콘텐츠센터 본부장'])
    expect(after[0].id).toBe(before.id)
  })
})

describe('본부장 결재선 저장 및 재편집', () => {
  it('저장 시 개인 ID 없이 부서·직책을 보내고 재조회 후에도 같은 선택을 유지한다', () => {
    const option = buildApproverRoleOptions(departments, positions).find((o) => o.departmentId === 11)!
    const selected: ApprovalLineTemplateApprover = { ...option, name: option.label, order: 1 }
    const [saved] = lineApproversToStepDtos([selected])
    expect(saved).toEqual({
      step_order: 1, step_type: 'APPROVAL', approver_user_id: null,
      approver_department_id: 11, approver_position_id: 3, is_required: true,
    })
    const reloaded = lineStepToApprover(step({ ...saved, id: 999 }), enrich)
    expect(reloaded).toMatchObject({ id: 'step-999', name: '운영 본부장', positionId: 3, departmentId: 11 })
    expect(lineApproversToStepDtos([reloaded])).toEqual([saved])
    expect(sameApproverTarget(reloaded, option)).toBe(true)
  })

  it('저장된 동일 본부장은 중복이며 다른 본부장이나 기안자의 본부장은 별도 역할이다', () => {
    const reloaded = lineStepToApprover(step(), enrich)
    const options = buildApproverRoleOptions(departments, positions)
    expect(sameApproverTarget(reloaded, options.find((o) => o.departmentId === 11)!)).toBe(true)
    expect(sameApproverTarget(reloaded, options.find((o) => o.departmentId === 12)!)).toBe(false)
    expect(sameApproverTarget(reloaded, options.find((o) => o.relative && o.position === '본부장')!)).toBe(false)
    expect(sameApproverTarget(reloaded, { id: '3' })).toBe(false)
  })

  it('역할 라벨을 복원하고 조회 정보가 없어도 고정 본부를 구분한다', () => {
    expect(lineStepToApprover(step({ approver_department_id: 12 }), enrich).name).toBe('개발 본부장')
    expect(lineStepToApprover(step({ approver_department_id: null }), enrich).name).toBe('기안자의 본부장')
    expect(lineStepToApprover(step({ approver_department_id: null, approver_position_id: 4 }), enrich).name).toBe('기안자의 팀장')
    expect(lineStepToApprover(step({ approver_department_id: null, approver_position_id: 1 }), enrich).name).toBe('회장')
    expect(lineStepToApprover(step(), { positionNameById: enrich.positionNameById }).name).toBe('(부서 #11) 본부장')
    expect(lineStepToApprover(step()).name).toBe('(부서 #11) (직책 #3)')
  })

  it('개인 결재자와 공람자의 저장·조회 방식은 유지한다', () => {
    const template = dtoToLineTemplate({
      id: 10, name: '결재선', is_global: true, is_active: true, used_form_count: 0, viewer_ids: [8],
      steps: [step({ approver_user_id: 7, approver_position_id: null, approver_department_id: null })],
    }, { userById: { 7: { name: '결재자' }, 8: { name: '공람자' } } })
    expect(template.approvers[0]).toMatchObject({ id: '7', name: '결재자' })
    expect(template.viewers[0]).toMatchObject({ id: '8', name: '공람자', type: 'cc' })
    expect(lineApproversToStepDtos(template.approvers)[0]).toMatchObject({
      approver_user_id: 7, approver_position_id: null, approver_department_id: null,
    })
    expect(sameApproverTarget(template.approvers[0], { id: '7' })).toBe(true)
    expect(sameApproverTarget(template.approvers[0], { id: '8' })).toBe(false)
  })
})
