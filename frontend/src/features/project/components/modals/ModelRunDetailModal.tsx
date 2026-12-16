import { useEffect, useState } from "react"
import { Button, CustomScrollArea, Dialog, EmptyState, LoadingState } from "@/components/ui"
import { formatModelRunDate, modelRunsApi, type ModelRunPublic } from "../../../../api/endpoints/modelRuns"
import { ANALYSIS_ICONS } from "./utils/acousticAnalysisOptions"
import "../../modals.css"
import "./ModelRunDetailModal.css"

const AiModelsIcon = ANALYSIS_ICONS.aiModels

interface ModelRunDetailModalProps {
    open: boolean
    modelRunId: number | null
    projectId?: number | null
    initialRun?: ModelRunPublic | null
    onClose: () => void
}

function statusBadgeClass(status: string): string {
    const normalized = status.toLowerCase().trim()
    if (normalized === "completed" || normalized === "finished" || normalized === "done") {
        return "data-badge data-badge-success"
    }
    if (normalized === "running") {
        return "data-badge data-badge-info"
    }
    if (normalized === "error" || normalized === "failed") {
        return "data-badge data-badge-danger"
    }
    if (normalized === "cancelled" || normalized === "warning") {
        return "data-badge data-badge-warning"
    }
    return "data-badge data-badge-neutral"
}

function formatParamValue(value: unknown): string {
    if (value === null || value === undefined) return "—"
    if (typeof value === "object") {
        try {
            return JSON.stringify(value)
        } catch {
            return String(value)
        }
    }
    return String(value)
}

export function ModelRunDetailModal({
    open,
    modelRunId,
    projectId,
    initialRun,
    onClose,
}: ModelRunDetailModalProps) {
    const [run, setRun] = useState<ModelRunPublic | null>(null)
    const [loading, setLoading] = useState(false)
    const [errorMessage, setErrorMessage] = useState<string | null>(null)

    useEffect(() => {
        if (!open || modelRunId == null) {
            return
        }

        const matchedInitial =
            initialRun && initialRun.model_run_id === modelRunId ? initialRun : null
        setRun(matchedInitial)
        setErrorMessage(null)

        if (matchedInitial) {
            setLoading(false)
            return
        }

        let cancelled = false
        setLoading(true)
        modelRunsApi
            .getById(modelRunId, projectId, true)
            .then((data) => {
                if (!cancelled) {
                    setRun(data)
                }
            })
            .catch((err: unknown) => {
                if (!cancelled) {
                    const msg = err instanceof Error ? err.message : "Failed to load model run details"
                    setErrorMessage(msg)
                }
            })
            .finally(() => {
                if (!cancelled) {
                    setLoading(false)
                }
            })

        return () => {
            cancelled = true
        }
    }, [open, modelRunId, projectId, initialRun])

    const parameterEntries = run ? Object.entries(run.parameters ?? {}) : []

    return (
        <Dialog
            open={open}
            onClose={onClose}
            title={modelRunId != null ? `Model Run #${modelRunId}` : "Model Run"}
            width="640px"
            footer={
                <div className="app-modal-footer-actions">
                    <Button appearance="unstyled" className="app-modal-btn cancel" onClick={onClose}>
                        Close
                    </Button>
                </div>
            }
        >
            <CustomScrollArea variant="fill" maxHeight="70vh">
                <div className="model-run-detail-body">
                    {loading ? (
                        <LoadingState label="Loading model run details..." />
                    ) : errorMessage ? (
                        <EmptyState title="Unable to load model run" description={errorMessage} />
                    ) : !run ? (
                        <EmptyState title="No model run selected" />
                    ) : (
                        <>
                            <div className="model-run-detail-header">
                                <div className="model-run-detail-title-group">
                                    <div className="model-run-detail-model-name">
                                        <AiModelsIcon size={15} className="model-run-detail-model-icon" />
                                        {run.model_name}
                                    </div>
                                    <div className="model-run-detail-subtitle">
                                        {run.model_version ? `Version ${run.model_version}` : "Detector / built-in analyzer"}
                                        {run.model_id != null ? ` · Model #${run.model_id}` : ""}
                                    </div>
                                </div>
                                <span className={statusBadgeClass(run.status)}>{run.status}</span>
                            </div>

                            <div className="model-run-detail-grid">
                                <div className="model-run-detail-field">
                                    <span className="model-run-detail-field-label">User</span>
                                    <span className="model-run-detail-field-value">{run.username || "Unknown"}</span>
                                </div>
                                <div className="model-run-detail-field">
                                    <span className="model-run-detail-field-label">Queue ID</span>
                                    <span className="model-run-detail-field-value">
                                        {run.queue_id != null ? `#${run.queue_id}` : "—"}
                                    </span>
                                </div>
                                <div className="model-run-detail-field">
                                    <span className="model-run-detail-field-label">Media Processed</span>
                                    <span className="model-run-detail-field-value">{run.media_count}</span>
                                </div>
                                <div className="model-run-detail-field">
                                    <span className="model-run-detail-field-label">Linked Annotations</span>
                                    <span className="model-run-detail-field-value">{run.annotation_count}</span>
                                </div>
                                <div className="model-run-detail-field">
                                    <span className="model-run-detail-field-label">Started At</span>
                                    <span className="model-run-detail-field-value">
                                        {run.started_at ? formatModelRunDate(run.started_at) : "—"}
                                    </span>
                                </div>
                                <div className="model-run-detail-field">
                                    <span className="model-run-detail-field-label">Ended At</span>
                                    <span className="model-run-detail-field-value">
                                        {run.ended_at ? formatModelRunDate(run.ended_at) : "—"}
                                    </span>
                                </div>
                                <div className="model-run-detail-field">
                                    <span className="model-run-detail-field-label">Created At</span>
                                    <span className="model-run-detail-field-value">
                                        {formatModelRunDate(run.created_at) || "—"}
                                    </span>
                                </div>
                                <div className="model-run-detail-field">
                                    <span className="model-run-detail-field-label">Project ID</span>
                                    <span className="model-run-detail-field-value">
                                        {run.project_id != null ? `#${run.project_id}` : "—"}
                                    </span>
                                </div>
                            </div>

                            {run.error ? (
                                <div className="model-run-detail-params-section">
                                    <span className="model-run-detail-field-label">Error</span>
                                    <div className="model-run-detail-error-box">{run.error}</div>
                                </div>
                            ) : null}

                            <div className="model-run-detail-params-section">
                                <span className="model-run-detail-field-label">Parameters</span>
                                {parameterEntries.length > 0 ? (
                                    <div className="model-run-detail-params-list">
                                        {parameterEntries.map(([key, value]) => (
                                            <div className="model-run-detail-param-row" key={key}>
                                                <div className="model-run-detail-param-key">{key}</div>
                                                <div className="model-run-detail-param-val">{formatParamValue(value)}</div>
                                            </div>
                                        ))}
                                    </div>
                                ) : (
                                    <div className="model-run-detail-empty-params">No parameters recorded.</div>
                                )}
                            </div>
                        </>
                    )}
                </div>
            </CustomScrollArea>
        </Dialog>
    )
}
