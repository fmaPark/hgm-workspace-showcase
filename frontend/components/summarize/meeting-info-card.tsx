import { AlertTriangle } from "lucide-react"
import { StatusBadge } from "@/components/status-badge"
import type { MeetingStatus, FailureCode } from "@/lib/api/types"
import { formatRelativeDate } from "@/lib/meeting-types"

const FAILURE_CODE_LABELS: Record<FailureCode, string> = {
  RECORDING_COMBINE_FAILED: '녹음 병합 실패',
  DRIVE_UPLOAD_FAILED: '드라이브 업로드 실패',
  STT_FAILED: '음성 변환 실패',
  STT_EMPTY_RESULT: '빈 음성 변환 결과',
  SUMMARY_FAILED: '회의록 요약 실패',
  ASANA_CONFIG_MISSING: '아사나 설정 누락',
  ASANA_TASK_CREATE_FAILED: '아사나 태스크 생성 실패',
  ASANA_SECTION_ADD_FAILED: '아사나 섹션 추가 실패',
  ASANA_ATTACHMENT_FAILED: '아사나 첨부 추가 실패',
  MANUAL_TRANSCRIBE_FAILED: '수동 음성 변환 실패',
  MANUAL_SUMMARY_FAILED: '수동 회의록 요약 실패',
  MANUAL_ASANA_UPLOAD_FAILED: '수동 아사나 업로드 실패',
  UNKNOWN_FAILED: '알 수 없는 실패',
}

const BLOCKED_CODES = new Set<FailureCode>(['RECORDING_COMBINE_FAILED', 'DRIVE_UPLOAD_FAILED'])

interface MeetingInfoCardProps {
  deptLabel: string
  authorNick: string
  startTime: string
  status: MeetingStatus
  failureCode?: FailureCode | null
  failureMessage?: string | null
}

export function MeetingInfoCard({
  deptLabel,
  authorNick,
  startTime,
  status,
  failureCode,
  failureMessage,
}: MeetingInfoCardProps) {
  const isBlocked = failureCode ? BLOCKED_CODES.has(failureCode) : false

  return (
    <div className="rounded-lg bg-gray-50 p-4">
      <p className="font-semibold text-foreground">
        {deptLabel}
      </p>
      <p className="mt-1 text-sm text-text-secondary">
        {authorNick}
      </p>
      <div className="mt-2 flex items-center justify-between">
        <span className="text-sm text-text-secondary">{formatRelativeDate(startTime)}</span>
        <StatusBadge status={status} />
      </div>

      {status === "FAILED" && failureCode && (
        <div className="mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2">
          <div className="flex items-center gap-1.5">
            <AlertTriangle className="size-3.5 shrink-0 text-red-700" />
            <p className="text-sm font-medium text-red-800">
              {FAILURE_CODE_LABELS[failureCode] ?? '알 수 없는 실패'}
            </p>
          </div>
          {isBlocked ? (
            <p className="mt-1 text-xs text-red-700">
              자동 처리 단계에서 발생한 오류입니다. 관리자에게 문의하세요.
            </p>
          ) : (
            failureMessage && (
              <p className="mt-1 text-xs text-red-600">{failureMessage}</p>
            )
          )}
        </div>
      )}
    </div>
  )
}
