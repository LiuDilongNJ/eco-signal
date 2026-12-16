import { useEffect, useMemo, useState } from "react"
import {
    Button,
    ConfigProvider,
    CustomScrollArea,
    FormDrawer,
    Radio,
    Space,
    message,
} from "@/components/ui"
import { ExternalLink } from "lucide-react"

import { useAppStore } from "@/store/useAppStore"
import { analysisApi } from "../../../../api/endpoints/analysis"
import { useAntdBrandConfig } from "../../hooks/useAntdBrandConfig"
import { RoiDetectorParamsFields } from "./RoiDetectorParamsFields"
import {
    ACOUSTIC_ANALYSIS_OPTIONS,
    type AcousticAnalysisType,
    validateRoiDetectorParams,
} from "./utils/acousticAnalysisOptions"
import { isSuccessfulDrawerResponse } from "./utils/isSuccessfulDrawerResponse"
import "./styles/RunAIModelsDrawer.css"

interface AcousticAnalysisDrawerProps {
    open: boolean
    mediaIds: number[]
    projectId: number | null
    maxFrequencyHint?: number | null
    onClose: () => void
    onSuccess?: () => void
}

function computeDefaultFrequencies(maxFrequencyHint?: number | null): { minFreq: number; maxFreq: number } {
    const hasHint = typeof maxFrequencyHint === "number" && Number.isFinite(maxFrequencyHint) && maxFrequencyHint > 2
    const defaultMax = hasHint ? Math.min(8000, Math.floor(maxFrequencyHint - 1)) : 8000
    const safeMax = Math.max(2, defaultMax)
    const defaultMin = Math.min(1000, Math.max(1, Math.floor(safeMax / 2)))
    return { minFreq: defaultMin, maxFreq: safeMax }
}

export function AcousticAnalysisDrawer({
    open,
    mediaIds,
    projectId,
    maxFrequencyHint,
    onClose,
    onSuccess,
}: AcousticAnalysisDrawerProps) {
    const isDark = useAppStore((s) => s.effectiveTheme === "dark")
    const themeCfg = useAntdBrandConfig(isDark)
    const [submitting, setSubmitting] = useState(false)
    const [selectedType, setSelectedType] = useState<AcousticAnalysisType>("roi_detector")
    const [minFreq, setMinFreq] = useState<number | null>(1000)
    const [maxFreq, setMaxFreq] = useState<number | null>(8000)
    const [tlen, setTlen] = useState<number | null>(2)
    const [th, setTh] = useState<number | null>(0)

    const targetMediaIds = useMemo(
        () =>
            Array.from(
                new Set(
                    mediaIds
                        .map((id) => Number(id))
                        .filter((id) => Number.isFinite(id) && id > 0),
                ),
            ),
        [mediaIds],
    )
    const isBatch = targetMediaIds.length > 1

    useEffect(() => {
        if (!open) return
        const defaults = computeDefaultFrequencies(maxFrequencyHint)
        setSelectedType("roi_detector")
        setMinFreq(defaults.minFreq)
        setMaxFreq(defaults.maxFreq)
        setTlen(2)
        setTh(0)
    }, [maxFrequencyHint, open])

    const handleRun = async () => {
        if (targetMediaIds.length === 0 || !projectId) return
        const validationError = validateRoiDetectorParams({ minFreq, maxFreq, tlen, th })
        if (validationError) {
            message.warning(validationError)
            return
        }

        setSubmitting(true)
        try {
            const res = await analysisApi.runAcousticIndices({
                project_id: projectId,
                media_ids: targetMediaIds,
                indices: [
                    {
                        analysis_type: "roi_detector",
                        params: {
                            min_freq: minFreq,
                            max_freq: maxFreq,
                            tlen,
                            th: th ?? 0,
                        },
                    },
                ],
            })
            const responseOk = isSuccessfulDrawerResponse(res.code, res.message)
            const queued = Array.isArray(res.data?.queued) ? res.data.queued : []
            const failed = Array.isArray(res.data?.failed) ? res.data.failed : []

            if (!responseOk && queued.length === 0) {
                message.error(res.message || "Failed to submit ROI detector job")
                return
            }

            if (queued.length > 0 && failed.length === 0) {
                message.success("Job added to your queue - check status under corresponding tab")
                onSuccess?.()
                onClose()
                return
            }

            if (queued.length > 0 && failed.length > 0) {
                const reason = failed[0]?.reason ? `: ${String(failed[0].reason)}` : ""
                message.warning(`${queued.length} job queued; ${failed.length} recording(s) skipped${reason}`)
                onSuccess?.()
                onClose()
                return
            }

            message.error(String(failed[0]?.reason || res.message || "Failed to submit ROI detector job"))
        } catch (err) {
            message.error(err instanceof Error ? err.message : "Failed to submit ROI detector job")
        } finally {
            setSubmitting(false)
        }
    }

    const actions = (
        <Space>
            <Button onClick={onClose} className="ai-models-btn-cancel" disabled={submitting}>
                Cancel
            </Button>
            <Button
                type="primary"
                loading={submitting}
                onClick={() => void handleRun()}
                className="ai-models-btn-save"
            >
                Run
            </Button>
        </Space>
    )

    return (
        <ConfigProvider theme={themeCfg}>
            <FormDrawer
                rootClassName="ai-models-drawer"
                maskClosable={false}
                closable={false}
                title={
                    <div style={{ fontWeight: 600, fontSize: 18, color: "var(--text-main)" }}>
                        {isBatch ? `Acoustic Analysis for ${targetMediaIds.length} Items` : "Acoustic Analysis"}
                    </div>
                }
                placement="right"
                open={open}
                onClose={() => {
                    if (!submitting) onClose()
                }}
                footer={<div className="ai-models-footer">{actions}</div>}
                styles={{
                    wrapper: { width: 480 },
                    body: { padding: 0, overflow: "hidden" },
                    header: { borderBottom: "none", padding: "24px 24px 0" },
                }}
            >
                <CustomScrollArea variant="fill">
                    <div style={{ padding: "24px" }}>
                        <div className="ai-models-container">
                            <div className="ai-models-gray-block">
                                {ACOUSTIC_ANALYSIS_OPTIONS.map((option, index) => {
                                    const isRoiDetector = option.type === "roi_detector"
                                    return (
                                        <div key={option.type}>
                                            {index > 0 ? <div className="ai-model-divider" /> : null}
                                            <div
                                                className={
                                                    isRoiDetector
                                                        ? "ai-model-section"
                                                        : "ai-model-section ai-model-section-disabled"
                                                }
                                            >
                                                <div className="ai-model-header">
                                                    <Radio
                                                        disabled={isRoiDetector ? submitting : true}
                                                        checked={selectedType === option.type}
                                                        onChange={() => {
                                                            if (isRoiDetector) setSelectedType(option.type)
                                                        }}
                                                    >
                                                        <span className="ai-model-title">{option.title}</span>
                                                    </Radio>
                                                    {!isRoiDetector ? (
                                                        <span className="ai-model-availability-tag">Player only</span>
                                                    ) : null}
                                                    <a
                                                        href={option.documentationUrl}
                                                        target="_blank"
                                                        rel="noreferrer"
                                                        className="ai-model-doc-link"
                                                        title={option.documentationLabel}
                                                        aria-label={option.documentationLabel}
                                                    >
                                                        <ExternalLink size={16} color="var(--brand)" />
                                                    </a>
                                                </div>
                                                <div className="ai-model-desc">{option.description}</div>

                                                {isRoiDetector && selectedType === option.type ? (
                                                    <RoiDetectorParamsFields
                                                        disabled={submitting}
                                                        minFreq={minFreq}
                                                        maxFreq={maxFreq}
                                                        tlen={tlen}
                                                        th={th}
                                                        onMinFreqChange={setMinFreq}
                                                        onMaxFreqChange={setMaxFreq}
                                                        onTlenChange={setTlen}
                                                        onThChange={setTh}
                                                    />
                                                ) : null}
                                            </div>
                                        </div>
                                    )
                                })}
                            </div>
                        </div>
                    </div>
                </CustomScrollArea>
            </FormDrawer>
        </ConfigProvider>
    )
}
