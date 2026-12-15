import { Input as ESInput } from "@/components/ui"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import {
    Alert,
    Button,
    ConfigProvider,
    Descriptions,
    Divider,
    Progress,
    Space,
    Tag,
    Typography,
    message,
} from "@/components/ui"
import { Download, FileArchive, Upload } from "lucide-react"

import { ApiError } from "@/api/client"
import {
    collectionBundleExportsApi,
    type CollectionBundleExport,
} from "@/api/endpoints/collectionBundleExports"
import {
    dataImportsApi,
    type DataImportStatus,
} from "@/api/endpoints/dataImports"
import { CustomScrollArea, FormDrawer, LoadingState } from "@/components/ui"
import { ConfirmDialog } from "./ConfirmDialog"
import { useAntdBrandConfig } from "@/features/project/hooks/useAntdBrandConfig"
import { useAppStore } from "@/store/useAppStore"
import { downloadFileFromUrl } from "@/utils/download"
import "./styles/CollectionBundleDrawers.css"

const CHUNK_SIZE = 5 * 1024 * 1024
const COLLECTION_BUNDLE_DRAWER_WIDTH = 480
const BASE_POLL_INTERVAL_MS = 2000
const MAX_POLL_INTERVAL_MS = 10000
const TERMINAL_POLL_HTTP_STATUSES = new Set([401, 403, 404])
const TERMINAL_IMPORT_STATUSES = new Set(["completed", "failed", "cancelled"])
const TERMINAL_EXPORT_STATUSES = new Set(["completed", "failed", "cancelled", "expired"])
const COUNT_LABELS: Record<string, string> = {
    collections: "Collections",
    project_links: "Project links",
    sites: "Sites",
    site_links: "Site links",
    media: "Media",
    audio: "Audio",
    photos: "Photos",
    media_files: "Media files",
    media_links: "Media links",
    previews: "Previews",
    annotations: "Annotations",
    reviews: "Reviews",
    labels: "Labels",
    label_links: "Label links",
    taxa: "Taxa",
    sensors: "Sensors",
    devices: "Devices",
    users: "Users",
    sound_classifications: "Sound classifications",
}

function countLabel(key: string): string {
    return COUNT_LABELS[key] ?? key.replace(/_/g, " ")
}

export function formatBundleCounts(counts: Record<string, number> | null | undefined): string {
    if (!counts) return ""

    const parts: string[] = []

    if (counts.sites !== undefined) {
        parts.push(`Sites: ${counts.sites}`)
    }

    if (counts.media !== undefined) {
        const subParts: string[] = []
        if (counts.audio !== undefined) {
            subParts.push(`${counts.audio} ${counts.audio === 1 ? "audio" : "audios"}`)
        }
        if (counts.photos !== undefined) {
            subParts.push(`${counts.photos} ${counts.photos === 1 ? "photo" : "photos"}`)
        }
        if (subParts.length > 0) {
            parts.push(`Media: ${counts.media} (${subParts.join(", ")})`)
        } else {
            parts.push(`Media: ${counts.media}`)
        }
    } else if (counts.audio !== undefined || counts.photos !== undefined) {
        const total = (counts.audio ?? 0) + (counts.photos ?? 0)
        const subParts: string[] = []
        if (counts.audio !== undefined) subParts.push(`${counts.audio} ${counts.audio === 1 ? "audio" : "audios"}`)
        if (counts.photos !== undefined) subParts.push(`${counts.photos} ${counts.photos === 1 ? "photo" : "photos"}`)
        parts.push(`Media: ${total} (${subParts.join(", ")})`)
    }

    if (counts.annotations !== undefined) {
        parts.push(`Annotations: ${counts.annotations}`)
    }

    if (counts.reviews !== undefined) {
        parts.push(`Reviews: ${counts.reviews}`)
    }

    if (counts.labels !== undefined) {
        parts.push(`Labels: ${counts.labels}`)
    }

    const handledKeys = new Set([
        "sites",
        "media",
        "audio",
        "photos",
        "media_files",
        "annotations",
        "reviews",
        "labels",
    ])
    for (const [key, value] of Object.entries(counts)) {
        if (!handledKeys.has(key)) {
            parts.push(`${countLabel(key)}: ${value}`)
        }
    }

    return parts.join(" · ")
}

function bundleDrawerStyles() {
    return {
        wrapper: {
            width: COLLECTION_BUNDLE_DRAWER_WIDTH,
        },
        header: {
            borderBottom: "none",
            color: "var(--text-main)",
        },
        body: {
            padding: 0,
            overflow: "hidden",
        },
        mask: {
            backdropFilter: "blur(4px)",
        },
    }
}

function formatBytes(value: number | null | undefined): string {
    if (value == null) return "—"
    if (value < 1024) return `${value} B`
    const units = ["KB", "MB", "GB", "TB"]
    let amount = value / 1024
    let index = 0
    while (amount >= 1024 && index < units.length - 1) {
        amount /= 1024
        index += 1
    }
    return `${amount.toFixed(amount >= 10 ? 1 : 2)} ${units[index]}`
}

type BundleStatusTone = "default" | "processing" | "success" | "error"

function statusTone(status: string): BundleStatusTone {
    if (status === "completed") return "success"
    if (status === "failed" || status === "expired") return "error"
    if (status === "running" || status === "queued" || status === "uploading") return "processing"
    return "default"
}

function statusTag(status: string) {
    return (
        <Tag className={`collection-bundle-drawer__status collection-bundle-drawer__status--${statusTone(status)}`}>
            {status}
        </Tag>
    )
}

function errorMessage(error: unknown, fallback: string): string {
    return error instanceof Error ? error.message : fallback
}

function isAbortError(error: unknown): boolean {
    return error instanceof Error && error.name === "AbortError"
}

function isTerminalPollError(error: unknown): boolean {
    return error instanceof ApiError && TERMINAL_POLL_HTTP_STATUSES.has(error.status)
}

function nextPollDelayMs(consecutiveFailures: number): number {
    if (consecutiveFailures <= 0) return BASE_POLL_INTERVAL_MS
    return Math.min(BASE_POLL_INTERVAL_MS * 2 ** consecutiveFailures, MAX_POLL_INTERVAL_MS)
}

interface UseResilientPollingOptions {
    enabled: boolean
    pollKey: string | null
    pollOnce: (signal: AbortSignal) => Promise<boolean>
    onRecovered?: () => void
    onTransientError: (error: unknown) => void
    onTerminalError: (error: unknown) => void
}

function useResilientPolling({
    enabled,
    pollKey,
    pollOnce,
    onRecovered,
    onTransientError,
    onTerminalError,
}: UseResilientPollingOptions) {
    const pollOnceRef = useRef(pollOnce)
    const onRecoveredRef = useRef(onRecovered)
    const onTransientErrorRef = useRef(onTransientError)
    const onTerminalErrorRef = useRef(onTerminalError)

    pollOnceRef.current = pollOnce
    onRecoveredRef.current = onRecovered
    onTransientErrorRef.current = onTransientError
    onTerminalErrorRef.current = onTerminalError

    useEffect(() => {
        if (!enabled || !pollKey) return
        let disposed = false
        let settled = false
        let inFlight = false
        let consecutiveFailures = 0
        let activeController: AbortController | null = null
        let timer: ReturnType<typeof setTimeout> | undefined

        const clearTimer = () => {
            if (timer !== undefined) {
                clearTimeout(timer)
                timer = undefined
            }
        }

        const schedulePoll = (delayMs: number) => {
            clearTimer()
            if (disposed || settled) return
            timer = setTimeout(() => {
                void poll()
            }, delayMs)
        }

        const poll = async () => {
            if (disposed || settled || inFlight) return
            inFlight = true
            const controller = new AbortController()
            activeController = controller
            try {
                const isDone = await pollOnceRef.current(controller.signal)
                if (disposed) return
                consecutiveFailures = 0
                onRecoveredRef.current?.()
                if (isDone) {
                    settled = true
                    return
                }
                schedulePoll(BASE_POLL_INTERVAL_MS)
            } catch (pollError: unknown) {
                if (disposed || isAbortError(pollError)) return
                if (isTerminalPollError(pollError)) {
                    settled = true
                    onTerminalErrorRef.current(pollError)
                    return
                }
                consecutiveFailures += 1
                onTransientErrorRef.current(pollError)
                schedulePoll(nextPollDelayMs(consecutiveFailures))
            } finally {
                inFlight = false
                if (activeController === controller) {
                    activeController = null
                }
            }
        }

        const handleImmediateRefresh = () => {
            if (disposed || settled || inFlight) return
            if (document.visibilityState === "hidden") return
            clearTimer()
            void poll()
        }

        document.addEventListener("visibilitychange", handleImmediateRefresh)
        window.addEventListener("online", handleImmediateRefresh)
        void poll()

        return () => {
            disposed = true
            clearTimer()
            activeController?.abort()
            document.removeEventListener("visibilitychange", handleImmediateRefresh)
            window.removeEventListener("online", handleImmediateRefresh)
        }
    }, [enabled, pollKey])
}

interface ImportBundleDrawerProps {
    open: boolean
    projectId: number | null
    onClose: () => void
    onImported: () => void | Promise<void>
}

export function ImportBundleDrawer({
    open,
    projectId,
    onClose,
    onImported,
}: ImportBundleDrawerProps) {
    const [file, setFile] = useState<File | null>(null)
    const [uploading, setUploading] = useState(false)
    const [uploadProgress, setUploadProgress] = useState(0)
    const [batchId, setBatchId] = useState<string | null>(null)
    const [status, setStatus] = useState<DataImportStatus | null>(null)
    const [error, setError] = useState<string | null>(null)
    const [pollWarning, setPollWarning] = useState<string | null>(null)
    const [pollTerminated, setPollTerminated] = useState(false)
    const [confirmOpen, setConfirmOpen] = useState(false)
    const completedBatchRef = useRef<string | null>(null)
    const onImportedRef = useRef(onImported)
    const fileInputRef = useRef<HTMLInputElement | null>(null)
    const openCycleRef = useRef(0)
    const isDark = useAppStore((state) => state.effectiveTheme === "dark")
    const drawerTheme = useAntdBrandConfig(isDark)

    onImportedRef.current = onImported

    const isActive =
        uploading ||
        (!!batchId && !pollTerminated && (!status || !TERMINAL_IMPORT_STATUSES.has(status.status)))

    useEffect(() => {
        if (!open) return
        openCycleRef.current += 1
        if (fileInputRef.current) fileInputRef.current.value = ""
        setFile(null)
        setUploading(false)
        setUploadProgress(0)
        setBatchId(null)
        setStatus(null)
        setError(null)
        setPollWarning(null)
        setPollTerminated(false)
        setConfirmOpen(false)
        completedBatchRef.current = null
    }, [open])

    useResilientPolling({
        enabled: open && !uploading,
        pollKey: batchId,
        pollOnce: async (signal) => {
            if (!batchId) return true
            const response = await dataImportsApi.getStatus(batchId, signal)
            setStatus(response.data)
            if (response.data.status === "completed") {
                if (completedBatchRef.current !== batchId) {
                    completedBatchRef.current = batchId
                    await onImportedRef.current()
                    message.success("Collection bundle imported successfully")
                }
                return true
            }
            return TERMINAL_IMPORT_STATUSES.has(response.data.status)
        },
        onRecovered: () => {
            setPollWarning(null)
            setPollTerminated(false)
        },
        onTransientError: (pollError) => {
            const detail = errorMessage(pollError, "Network error")
            setPollWarning(`Temporary connection issue (${detail}). Retrying automatically…`)
        },
        onTerminalError: (pollError) => {
            setPollWarning(null)
            setPollTerminated(true)
            setError(errorMessage(pollError, "Failed to query import status"))
        },
    })

    const startImport = useCallback(async () => {
        if (!projectId) {
            message.error("Please select a project first")
            return
        }
        if (!file) {
            message.error("Please select a ZIP bundle")
            return
        }
        if (!file.name.toLowerCase().endsWith(".zip")) {
            message.error("Offline import only accepts ZIP files")
            return
        }

        const openCycle = openCycleRef.current
        const isCurrentCycle = () => openCycleRef.current === openCycle

        setUploading(true)
        setUploadProgress(0)
        setStatus(null)
        setError(null)
        setPollWarning(null)
        setPollTerminated(false)
        completedBatchRef.current = null
        try {
            const session = await dataImportsApi.create(projectId, file.size)
            const nextBatchId = session.data.batch_id
            if (isCurrentCycle()) setBatchId(nextBatchId)
            const totalChunks = Math.max(1, Math.ceil(file.size / CHUNK_SIZE))
            for (let index = 0; index < totalChunks; index += 1) {
                const chunk = file.slice(index * CHUNK_SIZE, (index + 1) * CHUNK_SIZE)
                await dataImportsApi.uploadChunk({
                    batchId: nextBatchId,
                    filename: file.name,
                    chunkIndex: index,
                    totalChunks,
                    file: chunk,
                    fileSizeBytes: file.size,
                })
                if (isCurrentCycle()) {
                    setUploadProgress(Math.round(((index + 1) / totalChunks) * 100))
                }
            }
        } catch (uploadError: unknown) {
            if (isCurrentCycle()) {
                setBatchId(null)
                setError(errorMessage(uploadError, "Failed to upload collection bundle"))
            }
        } finally {
            if (isCurrentCycle()) setUploading(false)
        }
    }, [file, projectId])

    const reset = () => {
        if (isActive) return
        if (fileInputRef.current) fileInputRef.current.value = ""
        setFile(null)
        setUploadProgress(0)
        setBatchId(null)
        setStatus(null)
        setError(null)
        setPollWarning(null)
        setPollTerminated(false)
        setConfirmOpen(false)
    }

    const close = () => {
        if (isActive) {
            message.info("Import continues in the background. Check the Queue page for status.")
        }
        onClose()
    }

    const summary = status?.summary_json
    return (
        <ConfigProvider theme={drawerTheme}>
            <FormDrawer
                rootClassName="collection-bundle-drawer"
                open={open}
                onClose={close}
                title="Import Bundle"
                placement="right"
                closable={false}
                maskClosable={!isActive}
                styles={bundleDrawerStyles()}
                extra={
                    <Space>
                        <Button shape="round" onClick={reset} disabled={isActive}>Reset</Button>
                        <Button shape="round" onClick={close}>Close</Button>
                        <Button
                            type="primary"
                            shape="round"
                            icon={<Upload size={14} />}
                            loading={uploading}
                            disabled={!file || !projectId || isActive}
                            onClick={() => setConfirmOpen(true)}
                        >
                            Import
                        </Button>
                    </Space>
                }
            >
                <CustomScrollArea variant="fill">
                    <div className="collection-bundle-drawer__content">
                        <Alert
                            type="info"
                            showIcon
                            title="The bundle will be imported into the current project."
                            description="Only one ZIP bundle can be uploaded at a time. Referenced taxa, sensors/devices, users, sound classifications, and licenses are matched by stable identifiers (missing taxa, sensors/devices, and sound classifications are created automatically). Processing continues in the background after upload."
                        />
                        <div className="collection-bundle-drawer__file-picker">
                            <ESInput appearance="unstyled"
                                ref={fileInputRef}
                                type="file"
                                accept=".zip,application/zip"
                                disabled={isActive}
                                onChange={(event) => {
                                    const selected = event.target.files?.[0] ?? null
                                    if (selected && !selected.name.toLowerCase().endsWith(".zip")) {
                                        message.error("Please select a ZIP file")
                                        event.target.value = ""
                                        return
                                    }
                                    setFile(selected)
                                    setError(null)
                                }}
                            />
                            <Button
                                shape="round"
                                icon={<FileArchive size={14} />}
                                disabled={isActive}
                                onClick={() => fileInputRef.current?.click()}
                            >
                                Select ZIP Bundle
                            </Button>
                        </div>
                        {file && (
                            <Descriptions size="small" column={1} bordered>
                                <Descriptions.Item label="File">{file.name}</Descriptions.Item>
                                <Descriptions.Item label="Size">{formatBytes(file.size)}</Descriptions.Item>
                            </Descriptions>
                        )}
                        {(uploading || uploadProgress > 0) && (
                            <div className="collection-bundle-drawer__progress">
                                <Typography.Text>Upload progress</Typography.Text>
                                <Progress
                                    percent={uploadProgress}
                                    status={error ? "exception" : undefined}
                                    strokeColor={error ? "var(--danger)" : "var(--brand)"}
                                />
                            </div>
                        )}
                        {status && !uploading && uploadProgress === 100 && (
                            <>
                                <Divider />
                                <Descriptions size="small" column={1} bordered>
                                    <Descriptions.Item label="Status">
                                        {statusTag(status.status)}
                                    </Descriptions.Item>
                                    <Descriptions.Item label="Queue">{status.queue_id ?? "Preparing"}</Descriptions.Item>
                                    <Descriptions.Item label="Updated">{status.update_date}</Descriptions.Item>
                                </Descriptions>
                            </>
                        )}
                        {error || status?.error ? (
                            <Alert type="error" showIcon title={error || status?.error} />
                        ) : pollWarning ? (
                            <Alert type="warning" showIcon title={pollWarning} />
                        ) : null}
                        {summary && (
                            <>
                                <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                                    <Typography.Text type="secondary">Verification:</Typography.Text>
                                    {summary.signature_verified ? (
                                        <Tag className="collection-bundle-drawer__status collection-bundle-drawer__status--success">
                                            Federation Verified
                                        </Tag>
                                    ) : (
                                        <Tag className="collection-bundle-drawer__status">
                                            Checksums Verified (Unsigned)
                                        </Tag>
                                    )}
                                </div>
                                {(() => {
                                    const totalCreated = Object.values(summary.created_counts).reduce((a, b) => a + b, 0)
                                    const totalSkipped = Object.values(summary.skipped_counts).reduce((a, b) => a + b, 0)
                                    if (totalCreated === 0 && totalSkipped > 0) {
                                        return (
                                            <Alert
                                                type="info"
                                                showIcon
                                                title="All bundle items already exist in this database"
                                                description="All collections, sites, media, and annotations in this bundle already exist in the target database. They were safely skipped to prevent duplicate records."
                                            />
                                        )
                                    }
                                    if (totalCreated > 0 && totalSkipped > 0) {
                                        return (
                                            <Alert
                                                type="info"
                                                showIcon
                                                title="Some items already exist in this database"
                                                description="Items matching existing records were safely skipped to prevent duplicate records."
                                            />
                                        )
                                    }
                                    return null
                                })()}
                                <Descriptions title="Created" size="small" column={2} bordered>
                                    {Object.entries(summary.created_counts).map(([key, value]) => (
                                        <Descriptions.Item key={key} label={countLabel(key)}>{value}</Descriptions.Item>
                                    ))}
                                </Descriptions>
                                <Descriptions title="Skipped" size="small" column={2} bordered>
                                    {Object.entries(summary.skipped_counts).map(([key, value]) => (
                                        <Descriptions.Item key={key} label={countLabel(key)}>{value}</Descriptions.Item>
                                    ))}
                                </Descriptions>
                                {summary.conflicts.length > 0 && (
                                    <Alert
                                        type="warning"
                                        showIcon
                                        title={`${summary.conflicts.length} conflict(s)`}
                                        description={summary.conflicts.map((item) =>
                                            item.identifier
                                                ? `${item.resource_type} ${item.identifier}: ${item.reason}`
                                                : `${item.resource_type}: ${item.reason}`
                                        ).join("\n")}
                                    />
                                )}
                                {summary.warnings.length > 0 && (
                                    <Alert
                                        type="warning"
                                        showIcon
                                        title={`${summary.warnings.length} warning(s)`}
                                        description={summary.warnings.map((item) =>
                                            item.identifier
                                                ? `${item.resource_type} ${item.identifier}: ${item.message}`
                                                : `${item.resource_type}: ${item.message}`
                                        ).join("\n")}
                                    />
                                )}
                            </>
                        )}
                    </div>
                </CustomScrollArea>
                <ConfirmDialog
                    open={confirmOpen}
                    onClose={() => setConfirmOpen(false)}
                    title="Import Collection Bundle?"
                    message="This will import collections, sites, media, and annotations into the current project. If this bundle is from an external or unsigned source, its publisher identity cannot be verified with a Federation secret (only file checksums will be validated). Please ensure the file comes from a trusted source."
                    confirmLabel="Confirm & Import"
                    cancelLabel="Cancel"
                    variant="warning"
                    onConfirm={() => { void startImport() }}
                />
            </FormDrawer>
        </ConfigProvider>
    )
}

interface ExportBundleDrawerProps {
    open: boolean
    projectId: number | null
    collection: { collection_id: number; name?: string } | null
    onClose: () => void
}

export function ExportBundleDrawer({
    open,
    projectId,
    collection,
    onClose,
}: ExportBundleDrawerProps) {
    const [exports, setExports] = useState<CollectionBundleExport[]>([])
    const [activeId, setActiveId] = useState<string | null>(null)
    const [loading, setLoading] = useState(false)
    const [creating, setCreating] = useState(false)
    const [downloadingId, setDownloadingId] = useState<string | null>(null)
    const [error, setError] = useState<string | null>(null)
    const [pollWarning, setPollWarning] = useState<string | null>(null)
    const openCycleRef = useRef(0)
    const isDark = useAppStore((state) => state.effectiveTheme === "dark")
    const drawerTheme = useAntdBrandConfig(isDark)

    useEffect(() => {
        openCycleRef.current += 1
        if (!open || !projectId || !collection?.collection_id) {
            setExports([])
            setActiveId(null)
            setCreating(false)
            setDownloadingId(null)
            setError(null)
            setPollWarning(null)
            setLoading(false)
            return
        }

        const openCycle = openCycleRef.current
        setLoading(true)
        setError(null)
        setPollWarning(null)

        collectionBundleExportsApi
            .list(projectId, collection.collection_id)
            .then((response) => {
                if (openCycleRef.current !== openCycle) return
                const data = response.data || []
                setExports(data)
                const runningExport = data.find(
                    (item) => !TERMINAL_EXPORT_STATUSES.has(item.status),
                )
                if (runningExport) {
                    setActiveId(runningExport.export_id)
                }
            })
            .catch((loadError: unknown) => {
                if (openCycleRef.current !== openCycle) return
                setError(errorMessage(loadError, "Failed to load recent exports"))
            })
            .finally(() => {
                if (openCycleRef.current === openCycle) {
                    setLoading(false)
                }
            })
    }, [collection?.collection_id, open, projectId])

    useResilientPolling({
        enabled: open,
        pollKey: activeId,
        pollOnce: async (signal) => {
            if (!activeId) return true
            const response = await collectionBundleExportsApi.get(activeId, signal)
            setExports((previous) => {
                const exists = previous.some((item) => item.export_id === activeId)
                return exists
                    ? previous.map((item) => item.export_id === activeId ? response.data : item)
                    : [response.data, ...previous]
            })
            if (TERMINAL_EXPORT_STATUSES.has(response.data.status)) {
                if (response.data.status === "completed") {
                    message.success("Collection bundle is ready to download")
                }
                return true
            }
            return false
        },
        onRecovered: () => {
            setPollWarning(null)
        },
        onTransientError: (pollError) => {
            const detail = errorMessage(pollError, "Network error")
            setPollWarning(`Temporary connection issue (${detail}). Retrying automatically…`)
        },
        onTerminalError: (pollError) => {
            setPollWarning(null)
            setError(errorMessage(pollError, "Failed to query export status"))
        },
    })

    const selectedExports = useMemo(
        () => exports.filter((item) => item.collection_id === collection?.collection_id),
        [collection?.collection_id, exports],
    )

    const createExport = async () => {
        if (!projectId || !collection) return
        const openCycle = openCycleRef.current
        setCreating(true)
        setError(null)
        setPollWarning(null)
        try {
            const response = await collectionBundleExportsApi.create(
                projectId,
                collection.collection_id,
            )
            if (openCycleRef.current !== openCycle) return
            setExports((previous) => [
                response.data,
                ...previous.filter((item) => item.export_id !== response.data.export_id),
            ])
            setActiveId(response.data.export_id)
            message.success("Collection bundle export queued")
        } catch (createError: unknown) {
            if (openCycleRef.current === openCycle) {
                setError(errorMessage(createError, "Failed to create collection bundle export"))
            }
        } finally {
            if (openCycleRef.current === openCycle) setCreating(false)
        }
    }

    const download = async (item: CollectionBundleExport) => {
        setDownloadingId(item.export_id)
        try {
            const response = await collectionBundleExportsApi.createDownloadTicket(item.export_id)
            const url = collectionBundleExportsApi.getDownloadUrl(
                item.export_id,
                response.data.ticket,
            )
            downloadFileFromUrl(url, item.filename ?? `collection-${item.collection_id}.zip`)
            message.info("Download started in your browser.")
        } catch (downloadError: unknown) {
            message.error(errorMessage(downloadError, "Failed to download collection bundle"))
        } finally {
            setDownloadingId((current) => (current === item.export_id ? null : current))
        }
    }

    return (
        <ConfigProvider theme={drawerTheme}>
            <FormDrawer
                rootClassName="collection-bundle-drawer"
                open={open}
                onClose={onClose}
                title="Export Bundle"
                placement="right"
                closable={false}
                maskClosable={false}
                styles={bundleDrawerStyles()}
                extra={
                    <Space>
                        <Button shape="round" onClick={onClose}>Close</Button>
                        <Button
                            type="primary"
                            shape="round"
                            icon={<FileArchive size={14} />}
                            loading={creating}
                            disabled={!projectId || !collection}
                            onClick={() => void createExport()}
                        >
                            Export Bundle
                        </Button>
                    </Space>
                }
            >
                <CustomScrollArea variant="fill">
                    <div className="collection-bundle-drawer__content">
                        <Alert
                            type="info"
                            showIcon
                            title="An offline bundle includes media, sites, annotations, reviews, and labels."
                            description="Every audio and photo file is included. Generation fails if a source file is missing or ambiguous. Completed downloads remain available for 24 hours."
                        />
                        {collection && (
                            <Descriptions size="small" column={1} bordered>
                                <Descriptions.Item label="Collection">{collection.name || collection.collection_id}</Descriptions.Item>
                                <Descriptions.Item label="Collection ID">{collection.collection_id}</Descriptions.Item>
                            </Descriptions>
                        )}
                        {error && <Alert type="error" showIcon title={error} />}
                        {!error && pollWarning && <Alert type="warning" showIcon title={pollWarning} />}
                        <Divider />
                        <Typography.Title level={5} className="collection-bundle-drawer__section-title">
                            Recent exports
                        </Typography.Title>
                        {loading ? (
                            <div style={{ padding: "16px 0", textAlign: "center" }}>
                                <LoadingState size="sm" label="Loading recent exports..." />
                            </div>
                        ) : selectedExports.length === 0 ? (
                            <Typography.Text type="secondary">No recent exports for this collection.</Typography.Text>
                        ) : (
                            <div className="collection-bundle-drawer__records">
                                {selectedExports.map((item) => (
                                    <div
                                        className="collection-bundle-drawer__record"
                                        key={item.export_id}
                                    >
                                        <div className="collection-bundle-drawer__record-content">
                                            <Space wrap>
                                                {statusTag(item.status)}
                                                <Typography.Text>{item.filename || `Queue ${item.queue_id}`}</Typography.Text>
                                                <Typography.Text type="secondary">{formatBytes(item.size_b)}</Typography.Text>
                                            </Space>
                                            <Typography.Text type="secondary">
                                                Created: {item.creation_date}
                                                {item.expires_at ? ` · Expires: ${item.expires_at}` : ""}
                                            </Typography.Text>
                                            {item.error && <Alert type="error" showIcon title={item.error} />}
                                            {item.warnings && item.warnings.length > 0 && (
                                                <Alert type="warning" showIcon title={item.warnings.join("; ")} />
                                            )}
                                            {item.counts && (
                                                <Typography.Text type="secondary">
                                                    {formatBundleCounts(item.counts)}
                                                </Typography.Text>
                                            )}
                                            {item.status === "completed" && (
                                                <Button
                                                    shape="round"
                                                    icon={<Download size={14} />}
                                                    loading={downloadingId === item.export_id}
                                                    onClick={() => void download(item)}
                                                >
                                                    Download
                                                </Button>
                                            )}
                                        </div>
                                    </div>
                                ))}
                            </div>
                        )}
                    </div>
                </CustomScrollArea>
            </FormDrawer>
        </ConfigProvider>
    )
}
