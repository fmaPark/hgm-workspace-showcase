// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApprovalLineEditor, type Approver, type Member } from './approval-line-editor'

const unresolved: Approver = {
  id: 'unresolved-step-101', sourceStepId: 'template-101', name: '부서장 재지정',
  position: '', department: '기획팀', type: 'approver', order: 1,
  isRequired: true, requiresSelection: true,
}
const fixed: Approver = {
  id: '42', sourceStepId: 'template-102', name: '최종 승인자',
  position: '대표', department: '', type: 'approver', order: 2, isRequired: true,
}
const dynamic: Approver = {
  id: 'step-103', sourceStepId: 'template-103', name: '정상 동적 결재자',
  position: '본부장', department: '', type: 'approver', order: 3, isRequired: true,
}
const viewer: Approver = {
  id: '61', name: '공람 담당자', position: '팀원', department: '기획팀', type: 'cc', order: 4,
}
const members: Member[] = [
  { id: '52', assignmentId: 502, name: '새 담당자', position: '팀장', department: '기획팀', departmentId: 7 },
  { id: '42', assignmentId: 402, name: '최종 승인자', position: '대표', department: '기획팀', departmentId: 7 },
  { id: '61', assignmentId: 601, name: '공람 담당자', position: '팀원', department: '기획팀', departmentId: 7 },
]

function renderEditor(approvers = [unresolved, fixed, dynamic, viewer]) {
  const onApply = vi.fn()
  const onOpenChange = vi.fn()
  render(<ApprovalLineEditor
    open
    approvers={approvers}
    onApply={onApply}
    onOpenChange={onOpenChange}
    members={members}
  />)
  return { onApply, onOpenChange, dialog: screen.getByRole('dialog', { name: '결재선 수정' }) }
}

function selectMember(dialog: HTMLElement, name: string) {
  fireEvent.change(within(dialog).getByPlaceholderText('조직명 또는 직원명 검색'), {
    target: { value: name },
  })
  fireEvent.click(within(dialog).getByRole('button', { name: new RegExp(`${name}.*(?:팀장|대표|팀원)`) }))
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class {
    observe() {}
    unobserve() {}
    disconnect() {}
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('결재선 에디터의 미확정 단계 재지정', () => {
  it('미확정 필수 단계의 삭제·우회 적용과 정상 필수 단계의 공람 전환을 막는다', () => {
    const { dialog, onApply, onOpenChange } = renderEditor()

    expect((within(dialog).getByRole('button', { name: '1단계 부서장 재지정 삭제', hidden: true }) as HTMLButtonElement).disabled).toBe(true)
    expect((within(dialog).getByRole('button', { name: '1단계 순서 이동' }) as HTMLButtonElement).disabled).toBe(true)
    expect((within(dialog).getByRole('combobox', { name: '2단계 참여 유형' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(within(dialog).getByRole('button', { name: '결재선 적용' }))

    expect(screen.getByRole('alert').textContent).toContain('재지정이 필요한 단계')
    expect(onApply).not.toHaveBeenCalled()
    expect(onOpenChange).not.toHaveBeenCalled()
  })

  it('선택한 슬롯만 교체하고 원본 단계 식별자·필수 여부·순서와 다른 정상 결재자를 보존한다', () => {
    const { dialog, onApply, onOpenChange } = renderEditor()
    fireEvent.click(within(dialog).getByRole('button', { name: '1단계 결재자 지정' }))
    expect(screen.getByRole('status').textContent).toContain('1단계 결재자를 조직도에서 선택')
    selectMember(dialog, '새 담당자')

    expect(screen.queryByRole('status')).toBeNull()
    expect(within(dialog).queryByRole('button', { name: '1단계 결재자 지정' })).toBeNull()
    fireEvent.click(within(dialog).getByRole('button', { name: '결재선 적용' }))

    expect(onApply).toHaveBeenCalledExactlyOnceWith([
      {
        ...unresolved,
        id: '52', name: '새 담당자', position: '팀장', department: '',
        requiresSelection: false,
      },
      fixed, dynamic, viewer,
    ])
    expect(onOpenChange).toHaveBeenCalledExactlyOnceWith(false)
  })

  it('다른 결재 단계에 있는 사람도 슬롯에 지정할 수 있으며 삭제는 지정한 슬롯 하나에만 적용한다', () => {
    const { dialog, onApply } = renderEditor([{ ...unresolved, isRequired: false }, fixed, viewer])
    fireEvent.click(within(dialog).getByRole('button', { name: '1단계 결재자 지정' }))
    selectMember(dialog, '최종 승인자')
    fireEvent.click(within(dialog).getByRole('button', { name: '1단계 최종 승인자 삭제' }))
    fireEvent.click(within(dialog).getByRole('button', { name: '결재선 적용' }))

    expect(onApply).toHaveBeenCalledExactlyOnceWith([
      { ...fixed, order: 1 }, { ...viewer, order: 2 },
    ])
  })

  it('사용자가 선택하지 않은 미확정 선택 단계는 삭제할 수 있다', () => {
    const { dialog, onApply } = renderEditor([{ ...unresolved, isRequired: false }, fixed])
    fireEvent.click(within(dialog).getByRole('button', { name: '1단계 결재자 지정' }))
    fireEvent.click(within(dialog).getByRole('button', { name: '1단계 부서장 재지정 삭제' }))
    expect(screen.queryByRole('status')).toBeNull()
    fireEvent.click(within(dialog).getByRole('button', { name: '결재선 적용' }))

    expect(onApply).toHaveBeenCalledExactlyOnceWith([{ ...fixed, order: 1 }])
  })

  it('여러 미확정 단계 중 선택한 자리만 채우며 남은 선택 단계를 삭제한 뒤 적용할 수 있다', () => {
    const secondSlot = {
      ...unresolved, id: 'unresolved-step-104', sourceStepId: 'template-104',
      name: '본부장 재지정', order: 2,
    }
    const { dialog, onApply } = renderEditor([
      { ...unresolved, isRequired: false }, secondSlot, { ...fixed, order: 3 },
    ])
    fireEvent.click(within(dialog).getByRole('button', { name: '2단계 결재자 지정' }))
    selectMember(dialog, '새 담당자')
    fireEvent.click(within(dialog).getByRole('button', { name: '결재선 적용' }))
    expect(onApply).not.toHaveBeenCalled()
    expect(within(dialog).getByRole('button', { name: '1단계 결재자 지정' })).toBeDefined()
    fireEvent.click(within(dialog).getByRole('button', { name: '1단계 부서장 재지정 삭제' }))
    fireEvent.click(within(dialog).getByRole('button', { name: '결재선 적용' }))

    expect(onApply).toHaveBeenCalledExactlyOnceWith([
      {
        ...secondSlot, id: '52', name: '새 담당자', position: '팀장', department: '',
        requiresSelection: false, order: 1,
      },
      { ...fixed, order: 2 },
    ])
  })

  it('슬롯 교체 중에도 공람·협조에 이미 지정된 사람은 중복 선택하지 못한다', () => {
    const { dialog, onApply } = renderEditor()
    fireEvent.click(within(dialog).getByRole('button', { name: '1단계 결재자 지정' }))
    fireEvent.change(within(dialog).getByPlaceholderText('조직명 또는 직원명 검색'), {
      target: { value: '공람 담당자' },
    })
    const member = within(dialog).getByRole('button', { name: /공람 담당자.*추가됨/ })
    expect(member.getAttribute('aria-disabled')).toBe('true')
    fireEvent.click(member)
    fireEvent.click(within(dialog).getByRole('button', { name: '결재선 적용' }))

    expect(onApply).not.toHaveBeenCalled()
    expect(within(dialog).getByRole('button', { name: '1단계 결재자 지정' })).toBeDefined()
  })

  it('미확정 단계가 없는 일반 결재선은 기존처럼 사람을 마지막에 추가한다', () => {
    const { dialog, onApply } = renderEditor([{ ...fixed, order: 1 }])
    selectMember(dialog, '새 담당자')
    fireEvent.click(within(dialog).getByRole('button', { name: '결재선 적용' }))

    expect(onApply).toHaveBeenCalledExactlyOnceWith([
      { ...fixed, order: 1 },
      { id: '52', name: '새 담당자', position: '팀장', department: '', type: 'approver', isRequired: false, order: 2,
        manualSourceStep: { step_order: 2, approver_id: 52, step_type: 'APPROVAL', line_template_step_id: null } },
    ])
  })
})
