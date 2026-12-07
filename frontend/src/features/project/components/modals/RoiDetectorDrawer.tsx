import { useEffect, useMemo, useState } from "react"
import {
    Button,
    ConfigProvider,
    CustomScrollArea,
    FormDrawer,
    InputNumber,
    Space,
    message,
} from "@/components/ui"
import { ExternalLink } from "lucide-react"

import { useAppStore } from "@/store/useAppStore"
import { analysisApi } from "../../../../api/endpoints/analysis"
import { useAntdBrandConfig } from "../../hooks/useAntdBrandConfig"
import { isSuccessfulDrawerResponse } from "./utils/isSuccessfulDrawerResponse"
import "./styles/RunAIModelsDrawer.css"

interface RoiDetectorDrawerProps {
    open: boolean
    mediaIds: number[]
    projectId: number | null
    maxFrequencyHint?: number | null
    onClose: () => void
    onSuccess?: () => void
}

const ROI_DOC_URL = "https://scikit-maad.github.io/generated/maad.rois.find_rois_cwt.html"

function computeDefaultFrequencies(maxFrequencyHint?: number | null): { minFreq: number; maxFreq: number } {
    const hasHint = typeof maxFrequencyHint === "number" && Number.isFinite(maxFrequencyHint) && maxFrequencyHint > 2
    const defaultMax = hasHint ? Math.min(8000, Math.floor(maxFrequencyHint - 1)) : 8000
    const safeMax = Math.max(2, defaultMax)
    const defaultMin = Math.min(1000, Math.max(1, Math.floor(safeMax / 2)))
    return { minFreq: defaultMin, maxFreq: safeMax }
}

export function RoiDetectorDrawer({
    open,
    mediaIds,
    projectId,
    maxFrequencyHint,
    onClose,
    onSuccess,
}: RoiDetectorDrawerProps) {
    const isDark = useAppStore((s) => s.effectiveTheme === "dark")
    const themeCfg = useAntdBrandConfig(isDark)
    const [submitting, setSubmitting] = useState(false)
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
        setMinFreq(defaults.minFreq)
        setMaxFreq(defaults.maxFreq)
        setTlen(2)
        setTh(0)
    }, [maxFrequencyHint, open])

    const handleRun = async () => {
        if (targetMediaIds.length === 0 || !projectId) return
        if (minFreq == null || minFreq < 1) {
            message.warning("Min frequency must be at least 1 Hz")
            return
        }
        if (maxFreq == null || maxFreq <= minFreq) {
            message.warning("Max frequency must be greater than min frequency")
            return
        }
        if (tlen == null || tlen < 0.01) {
            message.warning("tlen must be at least 0.01 seconds")
            return
        }
        if (th != null && th < 0) {
            message.warning("th must be greater than or equal to 0")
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
                style={{ background: "var(--brand)", borderColor: "var(--brand)" }}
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
                        {isBatch ? `ROI Detector for ${targetMediaIds.length} Items` : "ROI Detector"}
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
                                <div className="ai-model-section">
                                    <div className="ai-model-header">
                                        <span className="ai-model-title">ROI Detector</span>
                                        <a
                                            href={ROI_DOC_URL}
                                            target="_blank"
                                            rel="noreferrer"
                                            className="ai-model-doc-link"
                                            title="ROI Detector documentation"
                                            aria-label="ROI Detector documentation"
                                        >
                                            <ExternalLink size={16} color="var(--brand)" />
                                        </a>
                                    </div>
                                    <div className="ai-model-desc">
                                        Find region of interest using known estimates of signal length and frequency limits.
                                    </div>

                                    <div className="ai-model-params">
                                        <div className="ai-model-params-title">Parameters:</div>

                                        <div className="ai-model-param-row">
                                            <div className="ai-model-param-label">
                                                flims (min) <span className="ai-model-param-sub">Lower frequency limit in Hz</span>
                                            </div>
                                            <InputNumber
                                                disabled={submitting}
                                                aria-label="ROI flims min (Hz)"
                                                className="ai-model-param-input"
                                                min={1}
                                                step={100}
                                                value={minFreq}
                                                onChange={setMinFreq}
                                            />
                                        </div>

                                        <div className="ai-model-param-row">
                                            <div className="ai-model-param-label">
                                                flims (max) <span className="ai-model-param-sub">Upper frequency limit in Hz</span>
                                            </div>
                                            <InputNumber
                                                disabled={submitting}
                                                aria-label="ROI flims max (Hz)"
                                                className="ai-model-param-input"
                                                min={2}
                                                step={100}
                                                value={maxFreq}
                                                onChange={setMaxFreq}
                                            />
                                        </div>

                                        <div className="ai-model-param-row">
                                            <div className="ai-model-param-label">
                                                tlen <span className="ai-model-param-sub">Temporal length of signal searched (in s). Default: 2</span>
                                            </div>
                                            <InputNumber
                                                disabled={submitting}
                                                aria-label="ROI tlen"
                                                className="ai-model-param-input"
                                                min={0.01}
                                                max={600}
                                                step={0.1}
                                                value={tlen}
                                                onChange={setTlen}
                                            />
                                        </div>

                                        <div className="ai-model-param-row">
                                            <div className="ai-model-param-label">
                                                th <span className="ai-model-param-sub">Threshold to binarize the output. Default: 0</span>
                                            </div>
                                            <InputNumber
                                                disabled={submitting}
                                                aria-label="ROI th"
                                                className="ai-model-param-input"
                                                min={0}
                                                step={0.05}
                                                value={th}
                                                onChange={setTh}
                                            />
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </CustomScrollArea>
            </FormDrawer>
        </ConfigProvider>
    )
}
