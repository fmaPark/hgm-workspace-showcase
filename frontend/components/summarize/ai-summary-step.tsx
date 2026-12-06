"use client"

import { useState } from "react"
import { Loader2, Check, AlertTriangle, Plus } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import type { MeetingStatus } from "@/components/status-badge"
import type {
  LlmModel,
  PromptPreset,
  KeywordSet,
} from "@/lib/summarize-types"
import { isStep2Enabled } from "@/lib/summarize-types"

interface AiSummaryStepProps {
  status: MeetingStatus
  llmModels: LlmModel[]
  prompts: PromptPreset[]
  keywords: KeywordSet[]
  selectedLlmModel: string
  onLlmModelChange: (value: string) => void
  selectedPrompt: string
  onPromptChange: (value: string) => void
  promptContent: string
  onPromptContentChange: (value: string) => void
  selectedKeyword: string
  onKeywordChange: (value: string) => void
  onStartSummarize: () => void
  onSavePrompt: (name: string) => void
  onCancelSavePrompt: () => void
  onEnterSaveMode: () => void
  isAddingPrompt: boolean
  isDirty: boolean
  savePromptLoading: boolean
  summarizeLoading?: boolean
  loading?: boolean
}

function StepIndicator({ status }: { status: MeetingStatus }) {
  if (status === "PROCESSING") {
    return (
      <span className="flex size-6 items-center justify-center rounded-full bg-blue-100">
        <Loader2 className="size-3.5 animate-spin text-blue-700" />
      </span>
    )
  }
  if (status === "SUMMARIZED" || status === "UPLOADED") {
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
      2
    </span>
  )
}

function StatusDisplay({ status }: { status: MeetingStatus }) {
  if (status === "PROCESSING") {
    return (
      <div className="flex items-center gap-1.5 text-sm text-blue-700">
        <Loader2 className="size-4 animate-spin" />
        <span>요약 중...</span>
      </div>
    )
  }
  if (status === "SUMMARIZED" || status === "UPLOADED") {
    return (
      <div className="flex items-center gap-1.5 text-sm text-green-700">
        <Check className="size-4" />
        <span>요약 완료</span>
      </div>
    )
  }
  if (status === "FAILED") {
    return (
      <div className="flex items-center gap-1.5 text-sm text-red-700">
        <AlertTriangle className="size-4" />
        <span>요약 실패</span>
      </div>
    )
  }
  return null
}

export function AiSummaryStep({
  status,
  llmModels,
  prompts,
  keywords,
  selectedLlmModel,
  onLlmModelChange,
  selectedPrompt,
  onPromptChange,
  promptContent,
  onPromptContentChange,
  selectedKeyword,
  onKeywordChange,
  onStartSummarize,
  onSavePrompt,
  onCancelSavePrompt,
  onEnterSaveMode,
  isAddingPrompt,
  isDirty,
  savePromptLoading,
  summarizeLoading = false,
  loading = false,
}: AiSummaryStepProps) {
  const enabled = isStep2Enabled(status)
  const isCompleted = status === "SUMMARIZED" || status === "UPLOADED"
  const isProcessingStatus = status === "PROCESSING"
  const shouldDisable = !enabled || isCompleted || isProcessingStatus

  const [saveName, setSaveName] = useState("")

  // 이름 중복 검사
  const isDuplicateName = saveName.trim().length > 0 &&
    prompts.some((p) => p.name === saveName.trim())

  function handleSave() {
    if (!saveName.trim() || isDuplicateName || savePromptLoading) return
    onSavePrompt(saveName.trim())
    setSaveName("")
  }

  function handleCancel() {
    setSaveName("")
    onCancelSavePrompt()
  }

  // 인라인 저장 UI (새로 저장 / + 추가 공용)
  const saveInlineUI = (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
      <Select
        value={selectedPrompt}
        onValueChange={onPromptChange}
        disabled={shouldDisable}
      >
        <SelectTrigger className="w-full sm:flex-1">
          <SelectValue placeholder="프롬프트 선택" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="__new__">
            <span className="flex items-center gap-1.5 text-primary">
              <Plus className="size-3.5" />
              프롬프트 추가
            </span>
          </SelectItem>
          {prompts.map((p) => (
            <SelectItem key={p.id} value={String(p.id)}>
              {p.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <Input
            placeholder="저장할 이름"
            value={saveName}
            onChange={(e) => setSaveName(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") handleSave() }}
            className="min-w-0 flex-1 sm:w-[160px]"
          />
          <Button
            size="sm"
            disabled={!saveName.trim() || isDuplicateName || savePromptLoading}
            onClick={handleSave}
            className="shrink-0"
          >
            {savePromptLoading ? (
              <>
                <Loader2 className="size-3.5 animate-spin" />
                저장중...
              </>
            ) : (
              "저장"
            )}
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={handleCancel}
            disabled={savePromptLoading}
            className="shrink-0"
          >
            취소
          </Button>
        </div>
        {isDuplicateName && (
          <p className="text-xs text-destructive">이미 사용 중인 이름입니다</p>
        )}
      </div>
    </div>
  )

  // 일반 드롭다운 UI
  const normalSelectUI = (
    <div className="flex items-center gap-2">
      <Select
        value={selectedPrompt}
        onValueChange={onPromptChange}
        disabled={shouldDisable}
      >
        <SelectTrigger className="w-full flex-1">
          <SelectValue placeholder="프롬프트 선택" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="__new__">
            <span className="flex items-center gap-1.5 text-primary">
              <Plus className="size-3.5" />
              프롬프트 추가
            </span>
          </SelectItem>
          {prompts.map((p) => (
            <SelectItem key={p.id} value={String(p.id)}>
              {p.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Button
        size="sm"
        variant="outline"
        onClick={onEnterSaveMode}
        disabled={shouldDisable || selectedPrompt === "__new__"}
        className="shrink-0"
      >
        새로 저장
      </Button>
    </div>
  )

  return (
    <div className="relative rounded-lg border border-border p-4">
      {/* Disabled overlay */}
      {!enabled && (
        <div className="absolute inset-0 z-10 flex items-center justify-center rounded-lg bg-card/80">
          <p className="text-sm font-medium text-muted-foreground">
            {"1단계 완료 후 설정 가능"}
          </p>
        </div>
      )}

      {/* Header */}
      <div className="flex items-center gap-2">
        <StepIndicator status={status} />
        <h3 className="text-sm font-semibold text-foreground">
          {"2단계: AI 요약"}
        </h3>
      </div>

      {/* Content */}
      <div className={`mt-4 flex flex-col gap-4 ${!enabled ? "opacity-50 pointer-events-none" : ""}`}>
        {/* LLM Model */}
        <div className="flex flex-col gap-1.5">
          <label className="text-sm font-medium text-foreground">
            LLM 모델
          </label>
          {loading ? (
            <Skeleton className="h-9 w-full md:w-[200px]" />
          ) : (
            <Select
              value={selectedLlmModel}
              onValueChange={onLlmModelChange}
              disabled={shouldDisable}
            >
              <SelectTrigger className="w-full md:w-[200px]">
                <SelectValue placeholder="모델 선택" />
              </SelectTrigger>
              <SelectContent>
                {llmModels.map((model) => (
                  <SelectItem key={model.id} value={String(model.id)}>
                    {model.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
        </div>

        {/* Prompt Select + Inline Save */}
        <div className="flex flex-col gap-1.5">
          <label className="text-sm font-medium text-foreground">
            프롬프트 선택
          </label>
          {loading ? (
            <Skeleton className="h-9 w-full" />
          ) : isAddingPrompt ? (
            saveInlineUI
          ) : (
            normalSelectUI
          )}
        </div>

        {/* Prompt Content */}
        <div className="flex flex-col gap-1.5">
          <div className="flex items-center gap-2">
            <label className="text-sm font-medium text-foreground">
              프롬프트 내용
            </label>
            {isDirty && !isAddingPrompt && (
              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-700">
                수정됨 — 저장 후 적용됩니다
              </span>
            )}
            {isAddingPrompt && (
              <span className="rounded-full bg-blue-100 px-2 py-0.5 text-xs font-medium text-blue-700">
                새 프롬프트
              </span>
            )}
          </div>
          {loading ? (
            <Skeleton className="h-[200px] w-full md:h-[200px]" />
          ) : (
            <Textarea
              value={promptContent}
              onChange={(e) => onPromptContentChange(e.target.value)}
              placeholder="요약 프롬프트를 입력하세요..."
              className="min-h-[150px] md:min-h-[200px]"
              disabled={shouldDisable}
            />
          )}
        </div>

        {/* Keyword Set */}
        <div className="flex flex-col gap-1.5">
          <label className="text-sm font-medium text-foreground">
            키워드 세트
          </label>
          {loading ? (
            <Skeleton className="h-9 w-full md:w-[200px]" />
          ) : (
            <Select
              value={selectedKeyword}
              onValueChange={onKeywordChange}
              disabled={shouldDisable}
            >
              <SelectTrigger className="w-full md:w-[200px]">
                <SelectValue placeholder="선택 안 함" />
              </SelectTrigger>
              <SelectContent>
                {keywords.map((kw) => (
                  <SelectItem key={kw.id} value={String(kw.id)}>
                    {kw.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
        </div>

        {/* Status Display */}
        <StatusDisplay status={status} />

        {/* Start Summarization Button */}
        {!isCompleted && !isProcessingStatus && (
          <Button
            onClick={onStartSummarize}
            disabled={!enabled || summarizeLoading}
            className="w-full bg-[#2E7D32] text-white hover:bg-[#256d29]"
          >
            {summarizeLoading ? (
              <>
                <Loader2 className="size-4 animate-spin" />
                요약 시작중...
              </>
            ) : (
              "요약 시작"
            )}
          </Button>
        )}
      </div>
    </div>
  )
}
