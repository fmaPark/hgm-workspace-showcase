import { describe, expect, it } from 'vitest'
import type {
  ApprovalLineTemplateDTO,
  ApprovalRequestDTO,
  ApprovalRequestStepDTO,
} from '@/lib/api/approval-dto'
import { getDraftApprovalLine } from '@/lib/approval/draft-approval-line'
import { editorApproversToParticipants, editorApproversToSubmitSteps } from '@/lib/approval/api-adapters'

const step = (overrides: Partial<ApprovalRequestStepDTO> = {}): ApprovalRequestStepDTO => ({
  id: 801,
  request_id: 'rejected-request',
  step_order: 1,
  approver_id: 41,
  step_type: 'APPROVAL',
  line_template_step_id: 101,
  approver_assignment_id: 501,
  approver_snapshot: { name: '기존 결재자', position: '팀장', department: '기획팀' },
  delegate_approver_id: 99,
  acted_by_id: 99,
  is_delegate_action: true,
  is_final_approval_action: true,
  status: 'REJECTED',
  acted_at: '2026-10-01T00:00:00Z',
  comment: '내용 수정 필요',
  ...overrides,
})

const request = (overrides: Partial<ApprovalRequestDTO> = {}): ApprovalRequestDTO => ({
  id: 'rejected-request',
  title: '인사이동신청서',
  content: {},
  status: 'REJECTED',
  form_template_id: 1,
  line_template_id: 10,
  steps: [step()],
  events: [],
  attachments: [],
  viewers: [{ id: 1, request_id: 'rejected-request', viewer_id: 61, read_at: '2026-10-01T00:00:00Z' }],
  collaborators: [{ id: 2, request_id: 'rejected-request', collaborator_id: 62, status: 'COMPLETED' }],
  comments: [],
  notifications: [],
  ...overrides,
})

const currentTemplate = (overrides: Partial<ApprovalLineTemplateDTO> = {}): ApprovalLineTemplateDTO => ({
  id: 20,
  name: '변경된 기본 결재선',
  is_global: true,
  is_active: true,
  viewer_ids: [71],
  steps: [{ id: 201, line_template_id: 20, step_order: 1, step_type: 'APPROVAL', approver_position_id: 3, is_required: true }],
  ...overrides,
})

const dynamicSnapshot = (selectors: { approver_department_id?: number | null; approver_position_id?: number | null } = {}) => ({
  id: 10,
  steps: [{
    id: 101, line_template_id: 10, step_order: 1, step_type: 'AGREEMENT',
    approver_user_id: null, approver_department_id: null, approver_position_id: null,
    is_required: true, ...selectors,
  }],
})

describe('재상신 결재선 복원 (#463)', () => {
  it('신규 기안의 명시적 미지정과 아직 로드되지 않은 기본 결재선을 구분한다', () => {
    expect(getDraftApprovalLine(undefined, null)).toEqual({ approvers: [], steps: [] })
    expect(getDraftApprovalLine(undefined, undefined)).toBeNull()
  })

  it('미지정으로 만든 초안에는 나중에 추가된 기본 결재선과 공람자를 끼워 넣지 않는다', () => {
    const source = request({ status: 'DRAFT', line_template_id: null, line_snapshot: null, steps: [] })
    const line = getDraftApprovalLine(source, currentTemplate())!
    expect(line.steps).toEqual([])
    expect(line.approvers.map(({ id, type }) => ({ id, type }))).toEqual([
      { id: '61', type: 'cc' }, { id: '62', type: 'collaborator' },
    ])
  })

  it('미지정 양식으로 상신한 기안도 재상신 시 직접 지정한 결재자를 유지한다', () => {
    const source = request({ line_template_id: null, line_snapshot: null,
      steps: [step({ line_template_step_id: null })] })
    const line = getDraftApprovalLine(source, currentTemplate())!
    expect(line.steps).toHaveLength(1)
    expect(line.steps[0]).toMatchObject({ approver_id: 41, line_template_step_id: null })
    expect(line.approvers.map((person) => person.id)).toEqual(['41', '61', '62'])
  })

  it.each(['REJECTED', 'DRAFT'] as const)('%s 기안의 동적 결재자는 원 단계로 다시 계산한다', (status) => {
    for (const selectors of [{ approver_position_id: 3 }, { approver_department_id: 7 }, {}]) {
      const source = request({ status, steps: [step({ step_type: 'AGREEMENT' })], line_snapshot: dynamicSnapshot(selectors) })
      const line = getDraftApprovalLine(source, currentTemplate())!

      expect(line.approvers[0]).toMatchObject({ id: 'step-101', name: '기존 결재자', isRequired: true })
      expect(line.steps).toEqual([{
        step_order: 1, step_type: 'AGREEMENT', line_template_step_id: 101,
        approver_id: null, approver_assignment_id: null, approver_snapshot: null,
      }])
      expect(source.steps[0].approver_id).toBe(41)
    }
  })

  it('공람만 수정해도 동적 결재자를 이전 담당자로 고정하지 않는다', () => {
    const line = getDraftApprovalLine(request({
      steps: [step({ step_type: 'AGREEMENT' })], line_snapshot: dynamicSnapshot(),
    }), currentTemplate())!
    const edited = line.approvers.filter((person) => person.type !== 'cc')

    expect(editorApproversToSubmitSteps(edited, line.steps)).toEqual(line.steps)
    expect(editorApproversToSubmitSteps(edited, line.steps)[0].approver_id).toBeNull()
    expect(editorApproversToParticipants(edited)).toEqual({ viewers: [], collaborators: [62] })
  })

  it('동적 단계를 삭제하고 사람을 직접 지정하면 명시적 결재자로 상신한다', () => {
    const line = getDraftApprovalLine(request({ line_snapshot: dynamicSnapshot() }), currentTemplate())!
    const explicit = [{ ...line.approvers[0], id: '41' }]

    expect(editorApproversToSubmitSteps(explicit, line.steps)).toEqual([{
      step_order: 1, step_type: 'APPROVAL', approver_id: 41, line_template_step_id: null,
      approver_assignment_id: undefined, approver_snapshot: undefined,
    }])
  })

  it('원 동적 단계와 일치하지 않는 사용자 지정 결재자는 그대로 유지한다', () => {
    const source = request({ steps: [step({ line_template_step_id: null })], line_snapshot: dynamicSnapshot() })
    const line = getDraftApprovalLine(source, currentTemplate())!

    expect(line.approvers[0].id).toBe('41')
    expect(line.steps[0]).toMatchObject({ approver_id: 41, approver_assignment_id: 501 })
  })

  it('고정 결재자와 불완전한 스냅샷의 결재자는 동적 단계로 추측하지 않는다', () => {
    const complete = dynamicSnapshot()
    for (const snapshot of [
      { ...complete, steps: [{ ...complete.steps[0], approver_user_id: 41 }] },
      { ...complete, steps: [{ id: 101, line_template_id: 10, step_order: 1, step_type: 'APPROVAL', is_required: true }] },
      { ...complete, steps: [{ ...complete.steps[0], approver_user_id: '잘못된 ID' }] },
      { ...complete, id: 20 },
    ]) {
      const line = getDraftApprovalLine(request({ line_snapshot: snapshot }), currentTemplate())!
      expect(line.approvers[0].id).toBe('41')
      expect(line.steps[0].approver_id).toBe(41)
    }
  })

  it('순서를 변경해도 동적 단계의 원 템플릿 참조와 합의 종류는 유지한다', () => {
    const line = getDraftApprovalLine(request({
      line_snapshot: dynamicSnapshot(),
      steps: [step({ step_type: 'AGREEMENT' }), step({ id: 802, step_order: 2, approver_id: 42, line_template_step_id: null })],
    }), currentTemplate())!
    const edited = line.approvers.map((person) => ({ ...person, order: person.id === '42' ? 1 : 2 }))

    expect(editorApproversToSubmitSteps(edited, line.steps)).toEqual([
      { ...line.steps[1], step_order: 1 }, { ...line.steps[0], step_order: 2 },
    ])
    expect(editorApproversToSubmitSteps(edited, line.steps)[1].approver_id).toBeNull()
  })

  it.each(['REJECTED', 'DRAFT'] as const)('%s 기안은 변경된 양식 대신 저장된 결재선·참여자를 사용한다', (status) => {
    const source = request({ status })
    const line = getDraftApprovalLine(source, currentTemplate())!

    expect(line.approvers.map(({ id, type }) => ({ id, type }))).toEqual([
      { id: '41', type: 'approver' },
      { id: '61', type: 'cc' },
      { id: '62', type: 'collaborator' },
    ])
    expect(line.steps[0]).toMatchObject({ approver_id: 41, line_template_step_id: 101 })
    expect(editorApproversToParticipants(line.approvers)).toEqual({ viewers: [61], collaborators: [62] })
    expect(source.steps[0].status).toBe('REJECTED')
  })

  it('저장된 결재 순서·합의 단계·소속 정보를 보존하고 이전 처리 상태는 전송하지 않는다', () => {
    const line = getDraftApprovalLine(request({ steps: [
      step({ id: 802, step_order: 2, approver_id: 42, step_type: 'AGREEMENT', line_template_step_id: 102 }),
      step(),
    ] }), currentTemplate())!

    expect(line.steps).toEqual([
      { step_order: 1, step_type: 'APPROVAL', approver_id: 41, line_template_step_id: 101, approver_assignment_id: 501, approver_snapshot: step().approver_snapshot },
      { step_order: 2, step_type: 'AGREEMENT', approver_id: 42, line_template_step_id: 102, approver_assignment_id: 501, approver_snapshot: step().approver_snapshot },
    ])
    expect(line.approvers.filter((person) => person.type === 'approver').map((person) => person.id)).toEqual(['41', '42'])
  })

  it('기존 기안이 먼저 로드되면 최신 양식 조회를 기다리지 않고 복원한다', () => {
    expect(getDraftApprovalLine(request(), undefined)?.steps[0].approver_id).toBe(41)
  })

  it('아직 상신하지 않은 이전 초안은 저장된 결재선 스냅샷을 사용한다', () => {
    const line = getDraftApprovalLine(request({
      status: 'DRAFT', steps: [], viewers: [], collaborators: [],
      line_snapshot: {
        id: 10, name: '기존 결재선',
        steps: [{ id: 101, line_template_id: 10, step_order: 1, step_type: 'APPROVAL', approver_user_id: null, approver_position_id: 3, is_required: true }],
      },
    }), currentTemplate())!

    expect(line.steps).toEqual([{ step_order: 1, step_type: 'APPROVAL', line_template_step_id: 101, approver_id: undefined }])
    expect(line.approvers.map((person) => person.id)).toEqual(['step-101'])
  })

  it('이전 결재선 정보가 없으면 다른 템플릿 단계를 대신 보내지 않는다', () => {
    expect(getDraftApprovalLine(request({ steps: [], line_snapshot: null }), currentTemplate())).toBeNull()
  })

  it('새 기안은 기본 결재선의 동적 단계와 기본 공람자를 사용한다', () => {
    const line = getDraftApprovalLine(undefined, currentTemplate())!

    expect(line.steps).toEqual([{ step_order: 1, step_type: 'APPROVAL', line_template_step_id: 201, approver_id: undefined }])
    expect(line.approvers.map((person) => person.id)).toEqual(['step-201', '71'])
  })

  it('같은 템플릿을 사용하는 미상신 초안은 현재 단계 정보를 사용할 수 있다', () => {
    const line = getDraftApprovalLine(request({ steps: [], viewers: [], collaborators: [] }), currentTemplate({
      id: 10, steps: [{ id: 101, line_template_id: 10, step_order: 1, step_type: 'APPROVAL', approver_user_id: 41, is_required: true }],
    }))!
    expect(line.steps[0]).toMatchObject({ approver_id: 41, line_template_step_id: 101 })
  })

  it('기본 결재선의 누락된 직책·부서는 디렉터리로 보강한다', () => {
    const line = getDraftApprovalLine(undefined, currentTemplate({ steps: [{
      id: 201, line_template_id: 20, step_order: 1, step_type: 'APPROVAL',
      approver_user_id: 41, is_required: true, display_info: { name: '저장된 이름' },
    }] }), { 41: { name: '현재 이름', position: '팀장', department: '기획팀' } })!

    expect(line.approvers[0]).toMatchObject({ name: '저장된 이름', position: '팀장', department: '기획팀' })
  })

  it('디렉터리가 늦게 도착해도 저장된 결재자와 참여자 ID를 바꾸지 않는다', () => {
    const source = request()
    const initial = getDraftApprovalLine(source, currentTemplate())!
    const enriched = getDraftApprovalLine(source, currentTemplate(), {
      41: { name: '현재 이름', position: '파트장', department: '운영팀' },
      61: { name: '공람 담당자' },
      62: { name: '협조 담당자' },
    })!

    expect(enriched.steps).toEqual(initial.steps)
    expect(enriched.approvers.map((person) => person.id)).toEqual(initial.approvers.map((person) => person.id))
    expect(enriched.approvers[1].name).toBe('공람 담당자')
  })

  it('참여자만 편집해도 합의 단계와 원래 결재자 소속 정보를 유지한다', () => {
    const line = getDraftApprovalLine(request({ steps: [step({ step_type: 'AGREEMENT' })] }), currentTemplate())!
    const edited = line.approvers.filter((person) => person.type !== 'cc')

    expect(editorApproversToSubmitSteps(edited, line.steps)).toEqual(line.steps)
    expect(editorApproversToParticipants(edited)).toEqual({ viewers: [], collaborators: [62] })
  })

  it('결재자 순서를 변경해도 각 단계 종류와 템플릿 참조는 해당 결재자를 따른다', () => {
    const line = getDraftApprovalLine(request({ steps: [
      step(),
      step({ id: 802, step_order: 2, approver_id: 42, step_type: 'AGREEMENT', line_template_step_id: 102 }),
    ] }), currentTemplate())!
    const edited = line.approvers.map((person) => ({
      ...person, order: person.id === '42' ? 1 : person.id === '41' ? 2 : person.order,
    }))

    expect(editorApproversToSubmitSteps(edited, line.steps)).toEqual([
      { ...line.steps[1], step_order: 1 },
      { ...line.steps[0], step_order: 2 },
    ])
  })

  it('다른 템플릿 단계가 섞인 스냅샷은 상신 결재선으로 복원하지 않는다', () => {
    const source = request({ steps: [], line_snapshot: {
      id: 10, steps: [{ id: 201, line_template_id: 20, step_order: 1, step_type: 'APPROVAL', is_required: true }],
    } })
    expect(getDraftApprovalLine(source, currentTemplate())).toBeNull()
  })
})
