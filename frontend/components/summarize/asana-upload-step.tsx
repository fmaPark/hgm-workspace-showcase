"use client"

import { Loader2, Check, AlertTriangle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { UploadUnsupportedTooltip } from "@/components/upload-unsupported-tooltip"
import type { MeetingStatus } from "@/components/status-badge"

interface AsanaUploadStepProps {
  status: MeetingStatus
  hasAsanaConfig: boolean
  summaryPath: string | null
  onStartAsana: () => void
  uploading?: boolean
}

function StepIndicator({ status }: { status: MeetingStatus }) {
  if (status === "PROCESSING") {
    return (
      <span className="flex size-6 items-center justify-center rounded-full bg-blue-100">
        <Loader2 className="size-3.5 animate-spin text-blue-700" />
      </span>
    )
  }
  if (status === "UPLOADED") {
    return (
      <span className="flex size-6 items-center justify-center rounded-full bg-green-100">
        <Check className="size-3.5 text-green-700" />
      </span>
    )
  }
  if (status === "FAILED") {
    return (
      <span className="flex size-6 items-center justify-center rounded-full bg-red-100">
        <AlertTriangle className="size-3.5 text-red-700" />
      </span>
    )
  }
  return (
    <span className="flex size-6 items-center justify-center rounded-full bg-gray-200 text-xs font-semibold text-gray-600">
      3
    </span>
  )
}

function StatusDisplay({ status }: { status: MeetingStatus }) {
  if (status === "PROCESSING") {
    return (
      <div className="flex items-center gap-1.5 text-sm text-blue-700">
        <Loader2 className="size-4 animate-spin" />
        <span>업로드 중...</span>
      </div>
    )
  }
  if (status === "UPLOADED") {
    return (
      <div className="flex items-center gap-1.5 text-sm text-green-700">
        <Check className="size-4" />
        <span>업로드 완료</span>
      </div>
    )
  }
  if (status === "FAILED") {
    return (
      <div className="flex items-center gap-1.5 text-sm text-red-700">
        <AlertTriangle className="size-4" />
        <span>업로드 실패</span>
      </div>
    )
  }
  return null
}

export function AsanaUploadStep({
  status,
  hasAsanaConfig,
  summaryPath,
  onStartAsana,
  uploading = false,
}: AsanaUploadStepProps) {
  // STOPPED, TRANSCRIBED → 잠금 (이전 단계 미완)
  const enabled =
    status === "SUMMARIZED" ||
    status === "UPLOADED" ||
    status === "PROCESSING" ||
    status === "FAILED"
  const isCompleted = status === "UPLOADED"
  const isProcessingStatus = status === "PROCESSING"

  const buttonLabel =
    uploading || isProcessingStatus
      ? "업로드 중..."
      : status === "FAILED"
      ? "재시도"
      : "업로드 시작"

  return (
    <div className="relative rounded-lg border border-border p-4">
      {/* Disabled overlay */}
      {!enabled && (
        <div className="absolute inset-0 z-10 flex items-center justify-center rounded-lg bg-card/80">
          <p className="text-sm font-medium text-muted-foreground">
            {"2단계 완료 후 업로드 가능"}
          </p>
        </div>
      )}

      {/* Header */}
      <div className="flex items-center gap-2">
        <StepIndicator status={status} />
        <h3 className="text-sm font-semibold text-foreground">
          {"3단계: Plane 업로드"}
        </h3>
      </div>

      {/* Content */}
      <div className={`mt-4 flex flex-col gap-3 ${!enabled ? "opacity-50 pointer-events-none" : ""}`}>
        <StatusDisplay status={status} />

        {/* Summary not ready yet */}
        {enabled && hasAsanaConfig && !summaryPath && !isCompleted && !isProcessingStatus && (
          <p className="text-sm text-muted-foreground">
            요약이 완료되면 업로드할 수 있습니다.
          </p>
        )}

        {/* Action button */}
        {!isCompleted && !isProcessingStatus && (
          <UploadUnsupportedTooltip>
            <Button
              onClick={onStartAsana}
              disabled
              className="pointer-events-none w-full"
            >
              {uploading && <Loader2 className="size-4 animate-spin" />}
              {buttonLabel}
            </Button>
          </UploadUnsupportedTooltip>
        )}
      </div>
    </div>
  )
}
