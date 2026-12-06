"use client"

import { useState, useCallback, useEffect } from "react"
import {
  X,
  GripVertical,
  AlertCircle,
  Loader2,
  Lock,
  Eye,
  MessageSquare,
  CheckCircle,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { OrgMemberPicker, type OrgMember } from "@/components/org-member-picker"
import type { Department } from "@/lib/api/types"
import type { ApprovalRequestStepCreateDTO } from "@/lib/api/approval-dto"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

/* ─── Types ─── */

export type ApproverType = "approver" | "cc" | "collaborator"

export interface Approver {
  id: string
  name: string
  position: string
  department: string
  type: ApproverType
  /** 필수 결재자 (최종 승인권자 등) - 삭제 불가 */
  isRequired?: boolean
  /** 이전 동적 결재자를 복원할 수 없어 담당자를 직접 지정해야 하는 단계 */
  requiresSelection?: boolean
  /** 담당자를 교체해도 원래 단계의 종류·순서를 추적하는 식별자 */
  sourceStepId?: string
  /** 수동 단계의 종류·소속은 저장 후 재조회나 순서 변경에도 편집 중인 슬롯에 남긴다. */
  manualSourceStep?: ApprovalRequestStepCreateDTO
  order: number
}

export interface Member {
  id: string
  assignmentId: number
  name: string
  position: string
  department: string
  departmentId: number
}

export interface ApprovalLineEditorProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** 현재 결재선 */
  approvers: Approver[]
  /** 결재선 변경 콜백 */
  onApply: (approvers: Approver[]) => void
  /** 결재자로 추가 가능한 구성원 디렉터리 */
  members?: Member[]
  /** 조직도 구성을 위한 부서 목록 */
  departments?: Department[]
  /** 로딩 상태 */
  loading?: boolean
  /** 조직도 조회 상태 */
  directoryLoading?: boolean
  directoryError?: boolean
  onRetryDirectory?: () => void
}

/* ─── Helper Functions ─── */

function getInitials(name: string): string {
  return name.slice(0, 2)
}

function getApproverKey(approver: Approver): string {
  return approver.sourceStepId ?? approver.id
}

function getTypeLabel(type: ApproverType): string {
  switch (type) {
    case "approver":
      return "결재"
    case "cc":
      return "공람"
    case "collaborator":
      return "협조"
    default:
      return "결재"
  }
}

function getTypeIcon(type: ApproverType) {
  switch (type) {
    case "approver":
      return CheckCircle
    case "cc":
      return Eye
    case "collaborator":
      return MessageSquare
    default:
      return CheckCircle
  }
}

function getTypeBadgeStyle(type: ApproverType): { bg: string; text: string } {
  switch (type) {
    case "approver":
      return { bg: "bg-primary/10", text: "text-primary" }
    case "cc":
      return { bg: "bg-blue-100", text: "text-blue-700" }
    case "collaborator":
      return { bg: "bg-amber-100", text: "text-amber-700" }
    default:
      return { bg: "bg-primary/10", text: "text-primary" }
  }
}

/* ─── Approval Line Editor Modal ─── */

/**
 * 결재선 수정 모달 (DRF-03)
 *
 * - 결재/공람/협조 유형 선택
 * - 결재자 추가·순서 변경
 * - 필수 결재자(최종 승인권자) 삭제 불가
 * - 결재자 0명으로 적용 시 피드백 모달
 *
 * @see docs/features/apv/functional-spec.md DRF-03
 * @see docs/features/apv/user-flows.md 결재선수정
 */
export function ApprovalLineEditor({
  open,
  onOpenChange,
  approvers: initialApprovers,
  onApply,
  members = [],
  departments = [],
  loading = false,
  directoryLoading = false,
  directoryError = false,
  onRetryDirectory,
}: ApprovalLineEditorProps) {
  const [approvers, setApprovers] = useState<Approver[]>(initialApprovers)
  const [selectedType, setSelectedType] = useState<ApproverType>("approver")
  const [showNoApproverError, setShowNoApproverError] = useState(false)
  const [showUnresolvedError, setShowUnresolvedError] = useState(false)
  const [replacementTarget, setReplacementTarget] = useState<string | null>(null)
  const [draggedIndex, setDraggedIndex] = useState<number | null>(null)

  // open이 true가 될 때 initialApprovers로 상태를 초기화한다.
  // Radix Dialog는 외부 open prop 변경 시 onOpenChange(true)를 호출하지 않으므로 useEffect로 처리.
  useEffect(() => {
    if (!open) return
    setApprovers(initialApprovers)
    setSelectedType("approver")
    setShowNoApproverError(false)
    setShowUnresolvedError(false)
    setReplacementTarget(null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const handleOpenChange = useCallback(
    (value: boolean) => { onOpenChange(value) },
    [onOpenChange],
  )

  // Check if member is already in the approval line
  const isMemberInLine = useCallback(
    (memberId: string) => approvers.some((a) => a.id === memberId),
    [approvers]
  )

  // Add approver
  const handleAddApprover = useCallback(
    (member: OrgMember, departmentName: string) => {
      if (replacementTarget != null) {
        // 한 사람이 서로 다른 결재 단계를 맡을 수 있으므로 슬롯 교체는 중복 결재자를 허용한다.
        if (approvers.some((person) => person.id === member.id && person.type !== "approver")) return
        setApprovers((prev) => prev.map((person) =>
          getApproverKey(person) === replacementTarget && person.requiresSelection
            ? {
              ...person,
              sourceStepId: person.sourceStepId ?? person.id,
              id: member.id,
              name: member.name,
              position: member.position,
              department: departmentName,
              requiresSelection: false,
            }
            : person,
        ))
        setReplacementTarget(null)
        setShowUnresolvedError(false)
        return
      }
      if (isMemberInLine(member.id)) return

      const newApprover: Approver = {
        id: member.id,
        name: member.name,
        position: member.position,
        department: departmentName,
        type: selectedType,
        isRequired: false,
        order: approvers.length + 1,
        manualSourceStep: {
          step_order: approvers.length + 1,
          approver_id: Number(member.id),
          step_type: "APPROVAL",
          line_template_step_id: null,
        },
      }

      setApprovers((prev) => [...prev, newApprover])
      setShowNoApproverError(false)
    },
    [approvers, isMemberInLine, selectedType, replacementTarget]
  )

  // Remove approver (cannot remove required approvers)
  const handleRemoveApprover = useCallback((approverKey: string) => {
    setApprovers((prev) => {
      const approver = prev.find((a) => getApproverKey(a) === approverKey)
      if (approver?.isRequired) return prev // 필수 결재자 삭제 불가

      return prev
        .filter((a) => getApproverKey(a) !== approverKey)
        .map((a, index) => ({ ...a, order: index + 1 }))
    })
    setReplacementTarget((current) => current === approverKey ? null : current)
  }, [])

  // Change approver type
  const handleChangeType = useCallback(
    (approverKey: string, newType: ApproverType) => {
      setApprovers((prev) =>
        prev.map((a) => (getApproverKey(a) === approverKey && !a.isRequired && !a.requiresSelection
          ? {
              ...a, type: newType,
              manualSourceStep: a.manualSourceStep ?? (newType === "approver" && !a.sourceStepId ? {
                step_order: a.order, approver_id: Number(a.id), step_type: "APPROVAL", line_template_step_id: null,
              } : undefined),
            } : a))
      )
    },
    []
  )

  // Drag and drop handlers for reordering
  const handleDragStart = useCallback((index: number) => {
    if (approvers[index]?.isRequired || approvers[index]?.requiresSelection) return
    setDraggedIndex(index)
  }, [approvers])

  const handleDragOver = useCallback((e: React.DragEvent, index: number) => {
    e.preventDefault()
    e.dataTransfer.dropEffect = "move"
  }, [])

  const handleDrop = useCallback(
    (e: React.DragEvent, targetIndex: number) => {
      e.preventDefault()
      if (draggedIndex === null || draggedIndex === targetIndex) return

      setApprovers((prev) => {
        const newApprovers = [...prev]
        const [removed] = newApprovers.splice(draggedIndex, 1)
        newApprovers.splice(targetIndex, 0, removed)
        return newApprovers.map((a, index) => ({ ...a, order: index + 1 }))
      })
      setDraggedIndex(null)
    },
    [draggedIndex]
  )

  const handleDragEnd = useCallback(() => {
    setDraggedIndex(null)
  }, [])

  // Apply changes
  const handleApply = useCallback(() => {
    if (approvers.some((person) => person.requiresSelection)) {
      setShowUnresolvedError(true)
      return
    }
    // DRF-03: 결재자 0명으로 적용 시 피드백 모달
    const approverCount = approvers.filter((a) => a.type === "approver").length
    if (approverCount === 0) {
      setShowNoApproverError(true)
      return
    }

    onApply(approvers)
    onOpenChange(false)
  }, [approvers, onApply, onOpenChange])

  // Count by type
  const approverCount = approvers.filter((a) => a.type === "approver").length
  const ccCount = approvers.filter((a) => a.type === "cc").length
  const collaboratorCount = approvers.filter(
    (a) => a.type === "collaborator"
  ).length
  const replacementApprover = approvers.find((person) => getApproverKey(person) === replacementTarget)

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="w-[95vw] max-w-4xl sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle>결재선 수정</DialogTitle>
          <DialogDescription>
            결재자, 공람자, 협조자를 추가하고 순서를 변경할 수 있습니다
          </DialogDescription>
        </DialogHeader>

        <div className="flex min-w-0 flex-col gap-4">
          {showUnresolvedError && (
            <div role="alert" className="flex items-center gap-2 rounded-lg border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
              <AlertCircle className="size-4 shrink-0" />
              재지정이 필요한 단계의 결재자를 선택해 주세요.
            </div>
          )}
          {/* No Approver Error */}
          {showNoApproverError && (
            <div className="flex items-center gap-2 rounded-lg border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
              <AlertCircle className="size-4 shrink-0" />
              <span>
                결재자를 최소 1명 이상 지정해야 합니다. 결재자를 추가해주세요.
              </span>
            </div>
          )}

          {/* Type Summary */}
          <div className="flex items-center gap-2">
            <Badge variant="outline" className="gap-1">
              <CheckCircle className="size-3" />
              결재 {approverCount}명
            </Badge>
            <Badge variant="outline" className="gap-1">
              <Eye className="size-3" />
              공람 {ccCount}명
            </Badge>
            <Badge variant="outline" className="gap-1">
              <MessageSquare className="size-3" />
              협조 {collaboratorCount}명
            </Badge>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            {/* Left: Organization member search & add */}
            <div className="flex min-w-0 flex-col gap-3">
              <div className="flex items-center gap-2">
                <p className="flex-1 text-sm font-medium text-foreground">조직도</p>
                <Select
                  value={selectedType}
                  onValueChange={(v) => setSelectedType(v as ApproverType)}
                  disabled={replacementTarget != null}
                >
                  <SelectTrigger className="w-24">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="approver">결재</SelectItem>
                    <SelectItem value="cc">공람</SelectItem>
                    <SelectItem value="collaborator" disabled>
                      협조 (준비 중)
                    </SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {replacementApprover && (
                <div role="status" className="flex items-center gap-2 rounded-md border border-primary/30 bg-primary/5 p-2 text-sm">
                  <span className="flex-1">{replacementApprover.order}단계 결재자를 조직도에서 선택해 주세요.</span>
                  <Button type="button" variant="ghost" size="sm" onClick={() => setReplacementTarget(null)}>
                    지정 취소
                  </Button>
                </div>
              )}
              <OrgMemberPicker
                selectedIds={[]}
                disabledIds={approvers
                  .filter((approver) => replacementTarget == null || approver.type !== "approver")
                  .map((approver) => approver.id)}
                onSelect={handleAddApprover}
                members={members}
                departments={departments}
                heightClassName="h-[clamp(16rem,38vh,24rem)]"
                isLoading={directoryLoading}
                isLoadingError={directoryError}
                onRetry={onRetryDirectory}
              />
            </div>

            {/* Right: Current Approval Line */}
            <div className="flex min-w-0 flex-col gap-3">
              <p className="text-sm font-medium text-foreground">현재 결재선</p>
              <div className="h-[clamp(16rem,38vh,24rem)] overflow-y-auto rounded-lg border border-border">
                {approvers.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
                    결재자를 추가해주세요
                  </div>
                ) : (
                  <div className="divide-y divide-border">
                    {approvers.map((approver, index) => {
                      const typeStyle = getTypeBadgeStyle(approver.type)
                      const TypeIcon = getTypeIcon(approver.type)
                      const approverKey = getApproverKey(approver)
                      const cannotMove = approver.isRequired || approver.requiresSelection
                      return (
                        <div
                          key={approverKey}
                          draggable={!cannotMove}
                          onDragStart={() => handleDragStart(index)}
                          onDragOver={(e) => handleDragOver(e, index)}
                          onDrop={(e) => handleDrop(e, index)}
                          onDragEnd={handleDragEnd}
                          className={cn(
                            "flex items-center gap-2 p-3 transition-colors",
                            draggedIndex === index && "opacity-50",
                            replacementTarget === approverKey && "bg-primary/5"
                          )}
                        >
                          {/* Drag Handle */}
                          <button
                            type="button"
                            aria-label={`${approver.order}단계 순서 이동`}
                            className={cn(
                              "cursor-grab text-muted-foreground hover:text-foreground",
                              cannotMove &&
                                "cursor-not-allowed opacity-50"
                            )}
                            disabled={cannotMove}
                          >
                            <GripVertical className="size-4" />
                          </button>

                          {/* Order Number */}
                          <span className="flex size-6 items-center justify-center rounded-full bg-muted text-xs font-medium">
                            {approver.order}
                          </span>

                          {/* Avatar & Info */}
                          <Avatar className="size-8">
                            <AvatarFallback className="bg-primary/10 text-xs font-medium text-primary">
                              {getInitials(approver.name)}
                            </AvatarFallback>
                          </Avatar>
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-1">
                              <p className="truncate text-sm font-medium text-foreground">
                                {approver.name}
                              </p>
                              {approver.isRequired && (
                                <Lock className="size-3 text-muted-foreground" />
                              )}
                            </div>
                            <p className="truncate text-xs text-muted-foreground">
                              {approver.requiresSelection ? "재지정 필요" : approver.position}
                            </p>
                          </div>

                          {/* Type Select */}
                          {approver.requiresSelection ? (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              aria-label={`${approver.order}단계 결재자 지정`}
                              aria-pressed={replacementTarget === approverKey}
                              onClick={() => setReplacementTarget(approverKey)}
                            >
                              결재자 지정
                            </Button>
                          ) : (
                            <Select
                              value={approver.type}
                              disabled={approver.isRequired}
                              onValueChange={(v) =>
                                handleChangeType(approverKey, v as ApproverType)
                              }
                            >
                              <SelectTrigger
                                aria-label={`${approver.order}단계 참여 유형`}
                                className={cn(
                                  "h-7 w-16 gap-1 px-2 text-xs",
                                  typeStyle.bg,
                                  typeStyle.text
                                )}
                              >
                                <TypeIcon className="size-3" />
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="approver">결재</SelectItem>
                                <SelectItem value="cc">공람</SelectItem>
                                <SelectItem value="collaborator" disabled>
                                  협조 (준비 중)
                                </SelectItem>
                              </SelectContent>
                            </Select>
                          )}

                          {/* Remove Button */}
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            aria-label={`${approver.order}단계 ${approver.name} 삭제`}
                            className={cn(
                              "size-7 text-muted-foreground hover:text-destructive",
                              approver.isRequired && "invisible"
                            )}
                            onClick={() => handleRemoveApprover(approverKey)}
                            disabled={approver.isRequired}
                          >
                            <X className="size-4" />
                          </Button>
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
              {approvers.some((a) => a.isRequired) && (
                <p className="flex items-center gap-1 text-xs text-muted-foreground">
                  <Lock className="size-3" />
                  필수 결재자는 삭제할 수 없습니다
                </p>
              )}
            </div>
          </div>
        </div>

        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => handleOpenChange(false)}
            disabled={loading}
          >
            취소
          </Button>
          <Button type="button" onClick={handleApply} disabled={loading}>
            {loading ? (
              <>
                <Loader2 className="size-4 animate-spin" />
                적용 중...
              </>
            ) : (
              "결재선 적용"
            )}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
