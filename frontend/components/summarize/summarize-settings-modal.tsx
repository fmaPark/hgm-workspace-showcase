"use client"

import { useState, useEffect, useCallback, useMemo, useRef } from "react"
import { X } from "lucide-react"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog"
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetFooter,
} from "@/components/ui/sheet"
import { Button } from "@/components/ui/button"
import { Separator } from "@/components/ui/separator"
import { ConfirmDialog } from "@/components/confirm-dialog"
import { useIsMobile } from "@/hooks/use-mobile"

import type { Meeting } from "@/lib/meeting-types"
import { getDeptNames } from "@/lib/meeting-types"
import type { PromptPreset, StepStatuses } from "@/lib/summarize-types"
import { getInitialStepStatuses, mergeStepStatuses } from "@/lib/summarize-types"
import { useSttModels, useLlmModels, usePrompts, useKeywords, useCreatePrompt } from "@/lib/hooks/use-prompts"
import { useTranscribeMeeting, useSummarizeMeeting, useUploadSummary } from "@/lib/hooks/use-meetings"
import { useDepartmentAsanaConfig } from "@/lib/hooks/use-departments"

import { MeetingInfoCard } from "./meeting-info-card"
import { SttStep } from "./stt-step"
import { AiSummaryStep } from "./ai-summary-step"
import { AsanaUploadStep } from "./asana-upload-step"

interface SummarizeSettingsModalProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  meeting: Meeting | null
}

export function SummarizeSettingsModal({
  open,
  onOpenChange,
  meeting,
}: SummarizeSettingsModalProps) {
  const isMobile = useIsMobile()

  // API data queries
  const { data: sttModelNames = [], isLoading: sttLoading } = useSttModels({ enabled: open, staleTime: 0 })
  const { data: llmModelNames = [], isLoading: llmLoading } = useLlmModels({ enabled: open, staleTime: 0 })
  const { data: promptsData = [], isLoading: promptsLoading } = usePrompts({ enabled: open, staleTime: 0 })
  const { data: keywordsData = [], isLoading: keywordsLoading } = useKeywords({ enabled: open, staleTime: 0 })
  const { data: asanaConfig } = useDepartmentAsanaConfig(meeting?.department_id ?? null)

  const configLoading = sttLoading || llmLoading || promptsLoading || keywordsLoading
  const isAsanaConfigured = asanaConfig != null

  // Map API data to UI types
  const sttModels = useMemo(
    () => sttModelNames.map((name) => ({ id: name, name })),
    [sttModelNames]
  )
  const llmModels = useMemo(
    () => llmModelNames.map((name) => ({ id: name, name })),
    [llmModelNames]
  )
  const promptPresets: PromptPreset[] = useMemo(
    () =>
      promptsData.map((p) => ({
        id: p.id,
        name: p.name,
        content: p.prompts.map((t) => t.prompt_text).join("\n"),
        isGlobal: p.is_global,
      })),
    [promptsData]
  )
  const keywordSets = useMemo(
    () => [
      { id: 0, name: "선택 안 함" },
      ...keywordsData.map((k) => ({ id: k.id, name: k.name })),
    ],
    [keywordsData]
  )

  // Mutations
  const transcribeMutation = useTranscribeMeeting()
  const summarizeMutation = useSummarizeMeeting()
  const uploadMutation = useUploadSummary()
  const createPromptMutation = useCreatePrompt()

  // 단계별 status — meeting.id 변경 시 getInitialStepStatuses로 초기화
  const [steps, setSteps] = useState<StepStatuses>({
    stt: 'STOPPED', summary: 'STOPPED', asana: 'STOPPED', blocked: false,
  })

  // STT state
  const [selectedSttModel, setSelectedSttModel] = useState("")

  // AI Summary state
  const [selectedLlmModel, setSelectedLlmModel] = useState("")
  const [selectedPrompt, setSelectedPrompt] = useState("")
  const [promptContent, setPromptContent] = useState("")
  const [selectedKeyword, setSelectedKeyword] = useState("0")

  // 프롬프트 추가/편집 상태
  const [isAddingPrompt, setIsAddingPrompt] = useState(false)
  const prevSelectedPromptRef = useRef({ id: "", content: "" })

  // Close confirmation (when any step is processing)
  const [showCloseConfirm, setShowCloseConfirm] = useState(false)

  // Toast message
  const [toast, setToast] = useState<string | null>(null)

  // Reset state when modal opens or a different meeting is selected
  const meetingId = meeting?.id
  useEffect(() => {
    if (open && meeting) {
      setSteps(getInitialStepStatuses(meeting))
      setSelectedSttModel("")
      setSelectedLlmModel("")
      setSelectedPrompt("")
      setPromptContent("")
      setSelectedKeyword("0")
      setIsAddingPrompt(false)
      prevSelectedPromptRef.current = { id: "", content: "" }
      setShowCloseConfirm(false)
      setToast(null)
    }
    // meetingId 의존으로 폴링 업데이트 시 steps 초기화 방지
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, meetingId])

  // meeting prop이 부모의 폴링으로 갱신될 때마다 백엔드 진행 상태를 steps에 반영
  // (낙관적 PROCESSING은 mergeStepStatuses가 보존)
  const transcriptPath = meeting?.artifacts?.transcript_path ?? null
  const summaryPathsLen = meeting?.artifacts?.summary_paths?.length ?? 0
  useEffect(() => {
    if (!open || !meeting) return
    const next = getInitialStepStatuses(meeting)
    setSteps((prev) => mergeStepStatuses(prev, next))
    // status / failure_code / artifacts 변화에만 반응
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, meeting?.status, meeting?.failure_code, transcriptPath, summaryPathsLen])

  // Set defaults once config data is loaded
  useEffect(() => {
    if (!configLoading && open) {
      if (sttModels.length > 0 && !selectedSttModel) {
        setSelectedSttModel(sttModels[0].id)
      }
      if (llmModels.length > 0 && !selectedLlmModel) {
        setSelectedLlmModel(llmModels[0].id)
      }
      if (promptPresets.length > 0 && !selectedPrompt) {
        const firstPreset = promptPresets[0]
        setSelectedPrompt(String(firstPreset.id))
        setPromptContent(firstPreset.content)
        prevSelectedPromptRef.current = { id: String(firstPreset.id), content: firstPreset.content }
      }
    }
  }, [configLoading, open, sttModels, llmModels, promptPresets, selectedSttModel, selectedLlmModel, selectedPrompt])

  // Handle prompt preset change
  const handlePromptChange = useCallback(
    (value: string) => {
      if (value === "__new__") {
        // 추가 모드 진입: 이전 상태 저장 후 textarea 초기화
        prevSelectedPromptRef.current = { id: selectedPrompt, content: promptContent }
        setIsAddingPrompt(true)
        setSelectedPrompt("__new__")
        setPromptContent("")
        return
      }
      setIsAddingPrompt(false)
      setSelectedPrompt(value)
      const preset = promptPresets.find((p) => String(p.id) === value)
      if (preset) {
        setPromptContent(preset.content)
        prevSelectedPromptRef.current = { id: value, content: preset.content }
      }
    },
    [promptPresets, selectedPrompt, promptContent]
  )

  // Handle save new prompt — 저장 성공 시 새 프롬프트를 자동 선택
  const handleSavePrompt = useCallback(
    (name: string) => {
      createPromptMutation.mutate(
        { name, prompts: [{ type: "system", prompt_text: promptContent }] },
        {
          onSuccess: (newPrompt) => {
            const newId = String(newPrompt.id)
            const newContent = newPrompt.prompts.map((t) => t.prompt_text).join("\n")
            setSelectedPrompt(newId)
            setPromptContent(newContent)
            prevSelectedPromptRef.current = { id: newId, content: newContent }
            setIsAddingPrompt(false)
            showToast("프롬프트 저장 완료")
          },
          onError: () => {
            showToast("프롬프트 저장 실패")
          },
        }
      )
    },
    [promptContent, createPromptMutation]
  )

  // Handle cancel add/save prompt — 이전 선택으로 복원
  const handleCancelSavePrompt = useCallback(() => {
    const prev = prevSelectedPromptRef.current
    setIsAddingPrompt(false)
    setSelectedPrompt(prev.id)
    setPromptContent(prev.content)
  }, [])

  // Start STT conversion
  // 작업 접수 직후에는 낙관적으로 PROCESSING만 유지.
  // 실제 다음 단계 전환은 부모의 폴링이 갱신한 meeting prop을 기반으로 동기화 useEffect가 담당.
  const handleStartStt = useCallback(() => {
    if (!meeting) return
    setSteps(s => ({ ...s, stt: 'PROCESSING' }))
    transcribeMutation.mutate(
      { meetingId: meeting.id, data: { stt_model: selectedSttModel } },
      {
        onError: () => {
          setSteps(s => ({ ...s, stt: 'FAILED' }))
        },
      }
    )
  }, [meeting, selectedSttModel, transcribeMutation])

  // 프롬프트 저장 모드 진입 (부모에서 prevRef 보관 후 isAddingPrompt 활성화)
  const handleEnterSaveMode = useCallback(() => {
    prevSelectedPromptRef.current = { id: selectedPrompt, content: promptContent }
    setIsAddingPrompt(true)
  }, [selectedPrompt, promptContent])

  // 현재 textarea 내용이 선택된 preset과 다르면 dirty
  const isDirty = useMemo(() => {
    if (isAddingPrompt) return promptContent.trim().length > 0
    return promptContent !== prevSelectedPromptRef.current.content
  }, [isAddingPrompt, promptContent])

  // Start AI summarization
  const handleStartSummarize = useCallback(() => {
    if (!meeting) return

    // dirty 상태이면 먼저 저장을 유도
    if (isAddingPrompt || (selectedPrompt !== "__new__" && isDirty)) {
      if (!isAddingPrompt) {
        prevSelectedPromptRef.current = { id: selectedPrompt, content: promptContent }
        setIsAddingPrompt(true)
      }
      showToast("수정된 프롬프트를 저장한 후 요약을 시작할 수 있습니다")
      return
    }

    const selectedKw = keywordsData.find((k) => String(k.id) === selectedKeyword)
    const selectedPr = promptsData.find((p) => String(p.id) === selectedPrompt)

    summarizeMutation.mutate(
      {
        meetingId: meeting.id,
        data: {
          model: selectedLlmModel,
          instruction_name: selectedPr?.name ?? "",
          keywords_name: selectedKw?.name ?? "",
        },
      },
      {
        onSuccess: () => {
          showToast("요약을 시작합니다")
          // 작업 접수만 완료 → 낙관적 PROCESSING. 실제 SUMMARIZED 전이는 폴링 동기화로 반영
          setSteps(s => ({ ...s, summary: 'PROCESSING' }))
        },
        onError: () => {
          setSteps(s => ({ ...s, summary: 'FAILED' }))
        },
      }
    )
  }, [meeting, selectedLlmModel, selectedPrompt, selectedKeyword, isAddingPrompt, isDirty, promptContent, keywordsData, promptsData, summarizeMutation])

  // Start Asana upload
  const handleStartAsana = useCallback(() => {
    const summaryPath = meeting?.artifacts?.summary_paths?.[0]
    if (!meeting || !summaryPath) return
    setSteps(s => ({ ...s, asana: 'PROCESSING' }))
    uploadMutation.mutate(
      { meetingId: meeting.id, data: { summary_path: summaryPath } },
      {
        onSuccess: () => {
          showToast("Plane 업로드 완료")
          setSteps(s => ({ ...s, asana: 'UPLOADED' }))
          setTimeout(() => onOpenChange(false), 800)
        },
        onError: () => {
          setSteps(s => ({ ...s, asana: 'FAILED' }))
          showToast("Plane 업로드 실패")
        },
      }
    )
  }, [meeting, uploadMutation, onOpenChange])

  // Handle close attempt
  const handleCloseAttempt = useCallback(() => {
    const isAnyProcessing =
      steps.stt === 'PROCESSING' ||
      steps.summary === 'PROCESSING' ||
      steps.asana === 'PROCESSING'
    if (isAnyProcessing) {
      setShowCloseConfirm(true)
    } else {
      onOpenChange(false)
    }
  }, [steps, onOpenChange])

  // Toast helper
  function showToast(message: string) {
    setToast(message)
    setTimeout(() => setToast(null), 2500)
  }

  if (!meeting) return null

  const summaryPath = meeting.artifacts?.summary_paths?.[0] ?? null

  const modalContent = (
    <div className="flex flex-col gap-4">
      <MeetingInfoCard
        deptLabel={
          Object.values(getDeptNames(meeting.department_list))
            .filter(Boolean)
            .join(" / ") || "-"
        }
        authorNick={meeting.author_nick}
        startTime={meeting.start_time}
        status={meeting.status}
        failureCode={meeting.failure_code}
        failureMessage={meeting.failure_message}
      />

      <Separator />

      {/* blocked(자동단계 실패) 시 단계 컨테이너 비활성화 */}
      <div className={steps.blocked ? "pointer-events-none opacity-60" : undefined}>
        <div className="flex flex-col gap-4">
          <SttStep
            status={steps.stt}
            sttModels={sttModels}
            selectedSttModel={selectedSttModel}
            onSttModelChange={setSelectedSttModel}
            onStartStt={handleStartStt}
            loading={configLoading}
          />

          <AiSummaryStep
            status={steps.summary}
            llmModels={llmModels}
            prompts={promptPresets}
            keywords={keywordSets}
            selectedLlmModel={selectedLlmModel}
            onLlmModelChange={setSelectedLlmModel}
            selectedPrompt={selectedPrompt}
            onPromptChange={handlePromptChange}
            promptContent={promptContent}
            onPromptContentChange={setPromptContent}
            selectedKeyword={selectedKeyword}
            onKeywordChange={setSelectedKeyword}
            onStartSummarize={handleStartSummarize}
            onSavePrompt={handleSavePrompt}
            onCancelSavePrompt={handleCancelSavePrompt}
            onEnterSaveMode={handleEnterSaveMode}
            isAddingPrompt={isAddingPrompt}
            isDirty={isDirty}
            savePromptLoading={createPromptMutation.isPending}
            summarizeLoading={summarizeMutation.isPending}
            loading={configLoading}
          />

          <AsanaUploadStep
            status={steps.asana}
            hasAsanaConfig={isAsanaConfigured}
            summaryPath={summaryPath}
            onStartAsana={handleStartAsana}
            uploading={uploadMutation.isPending}
          />
        </div>
      </div>
    </div>
  )

  // Toast overlay
  const toastElement = toast && (
    <div className="pointer-events-none fixed inset-x-0 bottom-8 z-[100] flex justify-center">
      <div className="pointer-events-auto rounded-lg bg-foreground px-4 py-2.5 text-sm font-medium text-background shadow-lg">
        {toast}
      </div>
    </div>
  )

  // ── Mobile: Bottom Sheet (full height) ──
  if (isMobile) {
    return (
      <>
        <Sheet
          open={open}
          onOpenChange={(value) => {
            if (!value) {
              handleCloseAttempt()
            }
          }}
        >
          <SheetContent
            side="bottom"
            className="flex h-full flex-col gap-0 rounded-t-xl p-0 sm:max-w-none"
          >
            <SheetHeader className="flex flex-row items-center justify-between border-b border-border px-4 py-3">
              <SheetTitle className="text-base">요약 설정</SheetTitle>
              <button
                onClick={handleCloseAttempt}
                className="rounded-sm p-1 opacity-70 ring-offset-background transition-opacity hover:opacity-100 focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
                aria-label="닫기"
              >
                <X className="size-5" />
              </button>
            </SheetHeader>

            <div className="flex-1 overflow-y-auto px-4 py-4">
              {modalContent}
            </div>

            <SheetFooter className="border-t border-border px-4 py-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
              <Button
                variant="outline"
                onClick={handleCloseAttempt}
                className="w-full"
              >
                닫기
              </Button>
            </SheetFooter>
          </SheetContent>
        </Sheet>

        {toastElement}

        <ConfirmDialog
          open={showCloseConfirm}
          onOpenChange={setShowCloseConfirm}
          title="작업 진행 중"
          description="작업이 진행 중입니다. 모달을 닫아도 작업은 계속됩니다. 닫으시겠습니까?"
          confirmText="닫기"
          cancelText="취소"
          variant="default"
          onConfirm={() => {
            setShowCloseConfirm(false)
            onOpenChange(false)
          }}
          onCancel={() => setShowCloseConfirm(false)}
        />
      </>
    )
  }

  // ── Desktop: Centered Dialog ──
  return (
    <>
      <Dialog
        open={open}
        onOpenChange={(value) => {
          if (!value) {
            handleCloseAttempt()
          }
        }}
      >
        <DialogContent
          showCloseButton={false}
          className="flex max-h-[85vh] max-w-[800px] flex-col gap-0 p-0"
        >
          <DialogHeader className="flex flex-row items-center justify-between border-b border-border px-6 py-4">
            <DialogTitle className="text-lg">요약 설정</DialogTitle>
            <button
              onClick={handleCloseAttempt}
              className="rounded-sm p-1 opacity-70 ring-offset-background transition-opacity hover:opacity-100 focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
              aria-label="닫기"
            >
              <X className="size-5" />
            </button>
          </DialogHeader>

          <div className="flex-1 overflow-y-auto px-6 py-4">
            {modalContent}
          </div>

          <DialogFooter className="border-t border-border px-6 py-4">
            <Button variant="outline" onClick={handleCloseAttempt}>
              닫기
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {toastElement}

      <ConfirmDialog
        open={showCloseConfirm}
        onOpenChange={setShowCloseConfirm}
        title="작업 진행 중"
        description="작업이 진행 중입니다. 모달을 닫아도 작업은 계속됩니다. 닫으시겠습니까?"
        confirmText="닫기"
        cancelText="취소"
        variant="default"
        onConfirm={() => {
          setShowCloseConfirm(false)
          onOpenChange(false)
        }}
        onCancel={() => setShowCloseConfirm(false)}
      />
    </>
  )
}
