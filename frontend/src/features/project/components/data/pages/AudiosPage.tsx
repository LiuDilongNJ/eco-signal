import { Input as ESInput, Button as ESButton, DropdownMenu, message } from "@/components/ui"
/**
 * AudiosPage - Audios 数据页面
 */

import { useState, useCallback, useRef, useEffect } from "react"
import { DataPageLayout } from "../DataPageLayout"
import type { ColumnDef, FormFieldDef, RowData } from "../DataPageLayout"
import { createUuidColumn } from "../uuidColumn"
import { mediaApi } from "../../../../../api/endpoints/media"
import { useProjectStore } from "../../../stores/useProjectStore"
import {
    AudioLines,
    Link as LinkIcon,
    Tag as TagIcon,
    ListChecks as ListChecksIcon,
    Info,
    Waves,
    Download,
    ChevronDown,
} from "lucide-react"
import { ConfirmDialog } from "../../modals/ConfirmDialog"
import { UploadAudioDrawer } from "../../modals/UploadAudioDrawer"
import { EditMediaDrawer } from "../../modals/EditMediaDrawer"
import { BatchEditMediaDrawer, type BatchEditMediaRecord } from "../../modals/BatchEditMediaDrawer"
import { extractBatchTargets } from "../../modals/batchEditUtils"
import { LinkItemToCollectionsDrawer } from "../../modals/LinkItemToCollectionsDrawer"
import { SetLabelsDrawer } from "../../modals/SetLabelsDrawer"
import { AssignTasksDrawer } from "../../modals/AssignTasksDrawer"
import { RunAIModelsDrawer } from "../../modals/RunAIModelsDrawer"
import { AcousticIndicesDrawer } from "../../modals/AcousticIndicesDrawer"
import { AcousticAnalysisDrawer } from "../../modals/AcousticAnalysisDrawer"
import { ANALYSIS_ICONS } from "../../modals/utils/acousticAnalysisOptions"
import { AudioMetadataDrawer } from "../../modals/AudioMetadataDrawer"
import { ResampleAudioDrawer } from "../../modals/ResampleAudioDrawer"
import { downloadFile } from "@/utils/download"
import { buildMediaQueryParams } from "./mediaQueryParams"
import { useMediaTableData } from "./useMediaTableData"
import { useMediaDeletionConfirmation } from "./useMediaDeletionConfirmation"
import { useMediaUploadQueue } from "./useMediaUploadQueue"
import { isAbortError, pollAnalysisQueues } from "../../modals/utils/analysisQueuePolling"
import { useCreatorOptions } from "./useCreatorOptions"
import { usePermissions } from "@/hooks/usePermissions"
import { rowCan, selectionCan } from "../rowCapabilities"
import {
    openMediaDetailTab,
    renderLabelPills,
    selectedMediaIds,
} from "./mediaTablePresentation"

const AnalysisMenuIcon = ANALYSIS_ICONS.menu
const AiModelsIcon = ANALYSIS_ICONS.aiModels
const AcousticIndicesIcon = ANALYSIS_ICONS.acousticIndices
const AcousticAnalysisIcon = ANALYSIS_ICONS.acousticAnalysis

function formatIsMetadataDisplay(isMetadata: unknown): string {
    return isMetadata === true ? "metadata" : "file"
}

function isMetadataValue(value: unknown): boolean {
    return value === true || value === "true" || value === 1 || value === "1"
}

const COLUMNS: ColumnDef[] = [
    { key: "media_id", label: "ID", type: "number", width: "80px", sortable: true, filterable: true },
    createUuidColumn(),
    {
        key: "media_type",
        label: "Media Type",
        type: "text",
        width: "150px",
        sortable: true,
        filterable: true,
    },
    {
        key: "is_metadata",
        label: "Type",
        type: "text",
        width: "150px",
        sortable: true,
        filterable: true,
        renderCell: (value) => formatIsMetadataDisplay(value),
    },
    { key: "name", label: "Name", type: "text", width: "160px", sortable: true, filterable: true },
    { key: "filename", label: "Filename", type: "text", width: "200px", sortable: true, filterable: true },
    { key: "site_name", label: "Site", type: "text", width: "140px", sortable: true, filterable: true },
    { key: "sensor_name", label: "Sensor", type: "text", width: "200px", sortable: true, filterable: true },
    { key: "medium", label: "Medium", type: "text", width: "140px", sortable: true, filterable: true },
    { key: "sampling_rate_hz", label: "Sample Rate (Hz)", type: "text", width: "200px", sortable: true, filterable: true, filterType: "numberRange" },
    { key: "bit_depth", label: "Bit Depth", type: "text", width: "160px", sortable: true, filterable: true, filterType: "numberRange" },
    { key: "channel_num", label: "Channels", type: "text", width: "160px", sortable: true, filterable: true, filterType: "numberRange" },
    { key: "duration_s", label: "Duration (s)", type: "text", width: "180px", sortable: true, filterable: true, filterType: "numberRange" },
    { key: "size_b", label: "Size (Bytes)", type: "text", width: "180px", sortable: true, filterable: true, filterType: "numberRange" },
    { key: "recording_gain_db", label: "Gain (dB)", type: "text", width: "160px", sortable: true, filterable: true, filterType: "numberRange" },
    { key: "duty_cycle_recording", label: "Duty Rec (s)", type: "text", width: "180px", sortable: true, filterable: true, filterType: "numberRange" },
    { key: "duty_cycle_period", label: "Duty Period (s)", type: "text", width: "200px", sortable: true, filterable: true, filterType: "numberRange" },
    { key: "license_name", label: "License", type: "text", width: "200px", sortable: true, filterable: true },
    { key: "doi", label: "DOI", type: "text", width: "140px", sortable: true, filterable: true },
    { key: "note", label: "Note", type: "text", width: "200px", sortable: true, filterable: true },
    { key: "uploader_name", label: "Uploader", type: "text", width: "140px", sortable: true, filterable: true },
    { key: "creator_name", label: "Creator", type: "text", width: "140px", sortable: true, filterable: true },
    { key: "date_time", label: "Date Time", type: "date", width: "160px", sortable: true, filterable: true, filterType: "dateRange" },
    { key: "labels", label: "Labels", type: "text", width: "200px", sortable: false, filterable: true, filterSearch: true, renderCell: renderLabelPills },
]

const FORM_FIELDS: FormFieldDef[] = [] // Read only for now

export function AudiosPage() {
    const [editDrawerOpen, setEditDrawerOpen] = useState(false)
    const [editMediaId, setEditMediaId] = useState<number | null>(null)
    const [batchEditMediaIds, setBatchEditMediaIds] = useState<number[]>([])
    const [batchEditRecords, setBatchEditRecords] = useState<BatchEditMediaRecord[]>([])
    const [linkDrawerOpen, setLinkDrawerOpen] = useState(false)
    const [linkMediaIds, setLinkMediaIds] = useState<number[]>([])
    const [labelDrawerOpen, setLabelDrawerOpen] = useState(false)
    const [labelMediaIds, setLabelMediaIds] = useState<number[]>([])
    const [assignDrawerOpen, setAssignDrawerOpen] = useState(false)
    const [assignMediaIds, setAssignMediaIds] = useState<number[]>([])
    const [runAIDrawerOpen, setRunAIDrawerOpen] = useState(false)
    const [runAIMediaIds, setRunAIMediaIds] = useState<number[]>([])
    const [idxDrawerOpen, setIdxDrawerOpen] = useState(false)
    const [idxMediaIds, setIdxMediaIds] = useState<number[]>([])
    const [acousticAnalysisDrawerOpen, setAcousticAnalysisDrawerOpen] = useState(false)
    const [acousticAnalysisMediaIds, setAcousticAnalysisMediaIds] = useState<number[]>([])
    const [metadataMediaId, setMetadataMediaId] = useState<number | null>(null)
    const [resampleMediaIds, setResampleMediaIds] = useState<number[]>([])
    const audioInputRef = useRef<HTMLInputElement>(null)
    const mediaProcessingAbortRef = useRef<AbortController | null>(null)

    const currentProjectId = useProjectStore(s => s.currentProjectId)
    const currentCollectionId = useProjectStore(s => s.currentCollectionId)
    const pendingAudioDetailMediaId = useProjectStore(s => s.pendingAudioDetailMediaId)
    const clearPendingAudioDetailMediaId = useProjectStore(s => s.clearPendingAudioDetailMediaId)
    const {
        rows,
        totalRows,
        loading,
        setLoading,
        tableState,
        siteOptions,
        licenseOptions,
        sensorOptions,
        handleTableChange,
        refresh,
        loadAllMatchingRows,
        findKnownRow,
    } = useMediaTableData("audio", currentProjectId, currentCollectionId)
    const deletion = useMediaDeletionConfirmation(
        currentProjectId ? Number(currentProjectId) : null, currentCollectionId, "audio", refresh,
    )
    const uploadQueue = useMediaUploadQueue("audio", currentCollectionId)
    const { creatorOptions, creatorsLoading, currentUserId } = useCreatorOptions(currentProjectId, currentCollectionId)
    const { can } = usePermissions(currentProjectId, currentCollectionId)
    const canWriteMedia = can("media:write")
    const canReadMedia = can("media:read")

    useEffect(() => () => {
        mediaProcessingAbortRef.current?.abort()
    }, [])

    const refreshAfterMediaProcessing = useCallback(async (queueId: number) => {
        mediaProcessingAbortRef.current?.abort()
        const controller = new AbortController()
        mediaProcessingAbortRef.current = controller
        let timedOut = false
        const timeoutId = window.setTimeout(() => {
            timedOut = true
            controller.abort()
        }, 120_000)

        try {
            const summary = await pollAnalysisQueues([queueId], controller.signal)
            const failedStatus = summary.failed[0]
            if (failedStatus) {
                message.warning(failedStatus.error || failedStatus.warning || "Some audio files could not be processed.")
            }
            refresh()
        } catch (error) {
            if (timedOut) {
                message.info("Audio processing is taking longer than expected. Please refresh the table later to see the results.")
                refresh()
            } else if (!isAbortError(error)) {
                console.error("Failed to monitor audio processing queue:", error)
                message.info("Audio upload was submitted. Refresh the table later to see the processed files.")
            }
        } finally {
            window.clearTimeout(timeoutId)
            if (mediaProcessingAbortRef.current === controller) {
                mediaProcessingAbortRef.current = null
            }
        }
    }, [refresh])

    useEffect(() => {
        if (pendingAudioDetailMediaId == null) return
        setEditMediaId(pendingAudioDetailMediaId)
        setEditDrawerOpen(true)
        clearPendingAudioDetailMediaId()
    }, [pendingAudioDetailMediaId, clearPendingAudioDetailMediaId])

    const handleExport = useCallback(async () => {
        try {
            setLoading(true)
            const params = buildMediaQueryParams(
                "audio",
                tableState,
                { projectId: currentProjectId, collectionId: currentCollectionId },
                { includePagination: false },
            )
            const download = await mediaApi.exportAudioCsv(params)
            downloadFile(download)
        } catch (error: unknown) {
            console.error("Export error:", error)
            message.error(error instanceof Error ? error.message : "An error occurred while exporting")
        } finally {
            setLoading(false)
        }
    }, [tableState, currentProjectId, currentCollectionId, setLoading])

    const [downloadConfirmOpen, setDownloadConfirmOpen] = useState(false)
    const [pendingDownloadIds, setPendingDownloadIds] = useState<number[]>([])

    const runDownloadBatch = useCallback(async (ids: number[], projectId: number) => {
        const hideMsg = message.loading(`Downloading ${ids.length} audio file${ids.length > 1 ? "s" : ""}...`, 0)
        let succeeded = 0
        let failed = 0
        try {
            for (const [i, id] of ids.entries()) {
                const row = findKnownRow(id) ?? rows.find((r) => Number(r.media_id) === id)
                try {
                    const download = await mediaApi.downloadOriginalAudio(id, projectId)
                    const fallback = (typeof row?.filename === "string" && row.filename) || `${row?.name || "audio"}.wav`
                    downloadFile(download, fallback)
                    succeeded++
                } catch (err) {
                    console.error(`Failed to download audio ${id}:`, err)
                    failed++
                }
                if (i < ids.length - 1) {
                    await new Promise((resolve) => setTimeout(resolve, 250))
                }
            }
            if (failed === 0) {
                message.success(`Successfully downloaded ${succeeded} audio file${succeeded > 1 ? "s" : ""}`)
            } else {
                message.warning(`Downloaded ${succeeded} audio file(s), ${failed} failed`)
            }
        } finally {
            hideMsg()
        }
    }, [findKnownRow, rows])

    const handleDownloadAudios = useCallback(async (selectedRows: Set<unknown>) => {
        const selectedIds = selectedMediaIds(selectedRows)
        if (selectedIds.length === 0) {
            message.warning("Select audio files to download")
            return
        }
        if (!currentProjectId) {
            message.warning("Please select a project first")
            return
        }
        const projectId = Number(currentProjectId)
        const downloadableIds = selectedIds.filter((id) => {
            const row = findKnownRow(id) ?? rows.find((r) => Number(r.media_id) === id)
            return row && !isMetadataValue(row.is_metadata)
        })
        if (downloadableIds.length === 0) {
            message.warning("No audio files available for download in selection")
            return
        }
        if (downloadableIds.length > 10) {
            setPendingDownloadIds(downloadableIds)
            setDownloadConfirmOpen(true)
            return
        }
        await runDownloadBatch(downloadableIds, projectId)
    }, [currentProjectId, findKnownRow, rows, runDownloadBatch])

    const handleView = useCallback((selectedRowKeys: unknown[]) => {
        if (!canReadMedia) {
            message.warning("You do not have permission to view media files")
            return
        }
        if (selectedRowKeys.length === 0) {
            message.warning("Please select at least one media item to view")
            return
        }
        if (!currentProjectId) {
            message.warning("Please select a project first")
            return
        }
        const projectId = Number(currentProjectId)
        const viewableIds = [
            ...new Set(
                selectedRowKeys
                    .map((key) => Number(key))
                    .filter((mediaId) => {
                        if (!Number.isFinite(mediaId) || mediaId <= 0) return false
                        const row = findKnownRow(mediaId) ?? rows.find((r) => Number(r.media_id) === mediaId)
                        return !row || !isMetadataValue(row.is_metadata)
                    }),
            ),
        ]

        if (viewableIds.length === 0) {
            message.warning("No viewable media selected")
            return
        }

        for (const mediaId of viewableIds) {
            openMediaDetailTab(projectId, mediaId)
        }
    }, [canReadMedia, currentProjectId, findKnownRow, rows])

    const selectedRowsContainMetadata = useCallback((selectedRows: Set<unknown>, source: RowData[] = rows) => {
        const selectedIds = new Set(
            Array.from(selectedRows)
                .map((id) => Number(id))
                .filter((id) => Number.isFinite(id) && id > 0),
        )
        return Array.from(selectedIds).some((id) => {
            const row = source.find((item) => Number(item.media_id) === id) ?? findKnownRow(id)
            return Boolean(row && isMetadataValue(row.is_metadata))
        })
    }, [findKnownRow, rows])

    const selectedRowsContainNonAudio = useCallback((selectedRows: Set<unknown>, source: RowData[] = rows) => {
        const selectedIds = new Set(
            Array.from(selectedRows)
                .map((id) => Number(id))
                .filter((id) => Number.isFinite(id) && id > 0),
        )
        return Array.from(selectedIds).some((id) => {
            const row = source.find((item) => Number(item.media_id) === id) ?? findKnownRow(id)
            return Boolean(row && (isMetadataValue(row.is_metadata) || String(row.media_type).toLowerCase() !== "audio"))
        })
    }, [findKnownRow, rows])

    const addDropdownItems = [
        {
            key: 'audios',
            label: (<span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><AudioLines size={16} /> Audios</span>),
            onClick: () => audioInputRef.current?.click(),
        },
    ]

    return (
        <>
            {/* Hidden file inputs */}
            <ESInput appearance="unstyled" ref={audioInputRef} type="file" accept="audio/*" multiple style={{ display: 'none' }} onChange={async (event) => {
                const files = Array.from(event.target.files ?? [])
                event.target.value = ""
                await uploadQueue.startUploads(files)
            }} />

            <DataPageLayout
                title="Audios"
                importConfig={{
                    endpoint: "/v1/media/imports",
                    resourceKey: "audioMetadata",
                    importLabel: "Metadata",
                    instructionsLabel: "Metadata Instructions",
                    fields: { project_id: currentProjectId, collection_id: currentCollectionId, media_type: "audio" },
                    disabled: !canWriteMedia || !currentProjectId || !currentCollectionId || currentCollectionId === "all",
                    disabledReason: canWriteMedia
                        ? "Select a project and collection before importing audio metadata"
                        : "You do not have permission to import audio metadata",
                }}
                columns={COLUMNS}
                rows={rows}
                formFields={FORM_FIELDS}
                icon={AudioLines}
                loading={loading}
                serverSide={true}
                totalRows={totalRows}
                rowKey="media_id"
                onTableStateChange={handleTableChange}
                loadAllMatchingRows={loadAllMatchingRows}
                defaultSortKey="media_id"
                defaultSortDir="asc"
                allowMultiEdit={true}
                onEditCustom={(selectedRows, selectedRecords) => {
                    if (selectedRows.length === 1) {
                        const mediaId = Number(selectedRows[0])
                        setEditMediaId(mediaId)
                        setEditDrawerOpen(true)
                    } else if (selectedRows.length > 1) {
                        const { ids, records } = extractBatchTargets(selectedRows, selectedRecords ?? rows, "media_id")
                        setBatchEditMediaIds(ids)
                        setBatchEditRecords(records as unknown as BatchEditMediaRecord[])
                    } else {
                        message.warning('Please select an item to edit')
                    }
                }}
                onDeleteRequest={deletion.requestDeletion}
                deleteRequestPending={deletion.pending}
                renderCustomActions={(selectedRows, selectedRecords) => {
                    const source = selectedRecords ?? rows
                    const audioActionBlockedByMediaType = selectedRowsContainNonAudio(selectedRows, source)
                    const selectedIds = selectedMediaIds(selectedRows)
                    const audioActionDisabled = selectedRows.size === 0 || audioActionBlockedByMediaType
                    const canLinkSelection = selectionCan(selectedRows, source, "media_id", "link")
                    const canAssignSelection = selectionCan(selectedRows, source, "media_id", "assign")
                    const canRunAiModelsSelection = selectionCan(selectedRows, source, "media_id", "run_ai_models")
                    const canRunAcousticAnalysisSelection = selectionCan(selectedRows, source, "media_id", "run_analysis")
                    const chosen = source.filter((row) => selectedIds.includes(Number(row.media_id)))
                    const metadataRow = chosen.length === 1 ? chosen[0] : null
                    const canShowMetadata = Boolean(metadataRow && !isMetadataValue(metadataRow.is_metadata) && metadataRow.metadata_available)
                    const canResample = chosen.length > 0 && chosen.every((row) => !isMetadataValue(row.is_metadata) && rowCan(row, "edit"))
                    const canDownloadSelection = chosen.length > 0 && chosen.some((row) => !isMetadataValue(row.is_metadata))
                    const downloadDisabled = !canReadMedia || selectedRows.size === 0 || audioActionBlockedByMediaType || !canDownloadSelection
                    return (
                    <>
                        <ESButton
                            appearance="unstyled"
                            className="data-btn"
                            title={canLinkSelection
                                ? "Link the selected audio files to collections"
                                : "You do not have permission to link media"}
                            disabled={!canLinkSelection}
                            onClick={() => {
                                setLinkMediaIds(selectedIds)
                                setLinkDrawerOpen(true)
                            }}
                        >
                            <LinkIcon size={14} /> Link
                        </ESButton>
                        <ESButton appearance="unstyled" className="data-btn" title="Apply labels to the selected audio files" disabled={selectedRows.size === 0} onClick={() => {
                            setLabelMediaIds(selectedIds)
                            setLabelDrawerOpen(true)
                        }}>
                            <TagIcon size={14} /> Label
                        </ESButton>
                        <ESButton appearance="unstyled"
                            className="data-btn"
                            title={!canAssignSelection
                                ? "You do not have permission to assign tasks"
                                : audioActionBlockedByMediaType ? "Only audio files can be assigned" : "Assign the selected audio files to a user"}
                            disabled={!canAssignSelection || audioActionBlockedByMediaType}
                            onClick={() => {
                                if (audioActionBlockedByMediaType) {
                                    message.warning("Only audio files can be assigned.")
                                    return
                                }
                            setAssignMediaIds(
                                Array.from(selectedRows)
                                    .map((id) => Number(id))
                                    .filter((id) => Number.isFinite(id) && id > 0),
                            )
                            setAssignDrawerOpen(true)
                        }}>
                            <ListChecksIcon size={14} /> Assignment
                        </ESButton>
                        {(() => {
                            const analysisDisabled =
                                selectedRows.size === 0 ||
                                audioActionBlockedByMediaType ||
                                (!canRunAiModelsSelection && !canRunAcousticAnalysisSelection)
                            const analysisTitle = analysisDisabled
                                ? !canRunAiModelsSelection && !canRunAcousticAnalysisSelection
                                    ? "You do not have permission to run analysis tools"
                                    : audioActionBlockedByMediaType
                                        ? "Analysis tools are available for audio files only"
                                        : "Select audio files to run analysis tools"
                                : "Analysis tools"
                            return (
                                <span className="data-toolbar-tooltip-trigger" title={analysisTitle}>
                                    <DropdownMenu
                                        disabled={analysisDisabled}
                                        items={[
                                            {
                                                key: "ai-models",
                                                icon: <AiModelsIcon size={14} />,
                                                label: "AI Models",
                                                disabled: !canRunAiModelsSelection || audioActionDisabled,
                                                title: !canRunAiModelsSelection
                                                    ? "You do not have permission to run AI models"
                                                    : audioActionBlockedByMediaType
                                                        ? "AI models are available for audio files only"
                                                        : "Run an AI model on the selected audio files",
                                                onClick: () => {
                                                    if (audioActionBlockedByMediaType) {
                                                        message.warning("AI models are available for audio files only.")
                                                        return
                                                    }
                                                    setRunAIMediaIds(selectedIds)
                                                    setRunAIDrawerOpen(true)
                                                },
                                            },
                                            {
                                                key: "acoustic-indices",
                                                icon: <AcousticIndicesIcon size={14} />,
                                                label: "Acoustic Indices",
                                                disabled: !canRunAcousticAnalysisSelection || audioActionDisabled,
                                                title: !canRunAcousticAnalysisSelection
                                                    ? "You do not have permission to calculate acoustic indices"
                                                    : audioActionBlockedByMediaType
                                                        ? "Acoustic indices are available for audio files only"
                                                        : "Calculate acoustic indices for the selected audio files",
                                                onClick: () => {
                                                    if (audioActionBlockedByMediaType) {
                                                        message.warning("Acoustic indices are available for audio files only.")
                                                        return
                                                    }
                                                    setIdxMediaIds(selectedIds)
                                                    setIdxDrawerOpen(true)
                                                },
                                            },
                                            {
                                                key: "acoustic-analysis",
                                                icon: <AcousticAnalysisIcon size={14} />,
                                                label: "Acoustic Analysis",
                                                disabled: !canRunAcousticAnalysisSelection || audioActionDisabled,
                                                title: !canRunAcousticAnalysisSelection
                                                    ? "You do not have permission to run acoustic analysis"
                                                    : audioActionBlockedByMediaType
                                                        ? "Acoustic analysis is available for audio files only"
                                                        : "Run acoustic analysis on the selected audio files",
                                                onClick: () => {
                                                    if (audioActionBlockedByMediaType) {
                                                        message.warning("Acoustic analysis is available for audio files only.")
                                                        return
                                                    }
                                                    setAcousticAnalysisMediaIds(selectedIds)
                                                    setAcousticAnalysisDrawerOpen(true)
                                                },
                                            },
                                        ]}
                                    >
                                        <ESButton
                                            appearance="unstyled"
                                            type="button"
                                            className="data-btn"
                                            title={analysisTitle}
                                            disabled={analysisDisabled}
                                        >
                                            <AnalysisMenuIcon size={14} /> Analysis
                                            <ChevronDown size={14} className="data-btn__dropdown-icon" aria-hidden />
                                        </ESButton>
                                    </DropdownMenu>
                                </span>
                            )
                        })()}
                        <ESButton appearance="unstyled" className="data-btn" title={canShowMetadata ? "View audio metadata" : "Select one audio file with metadata"} disabled={!canShowMetadata} onClick={() => setMetadataMediaId(Number(metadataRow?.media_id))}><Info size={14} /> Metadata</ESButton>
                        <ESButton appearance="unstyled" className="data-btn" title={canResample ? "Resample selected recordings" : "Select editable audio files"} disabled={!canResample} onClick={() => setResampleMediaIds(selectedIds)}><Waves size={14} /> Resample</ESButton>
                        <ESButton
                            appearance="unstyled"
                            className="data-btn"
                            title={downloadDisabled
                                ? !canReadMedia
                                    ? "You do not have permission to download audio files"
                                    : "Select audio files to download"
                                : "Download original audio for selected records"}
                            disabled={downloadDisabled}
                            onClick={() => void handleDownloadAudios(selectedRows)}
                        >
                            <Download size={14} /> Download
                        </ESButton>
                    </>
                    )
                }}
                onExportCustom={handleExport}
                collectionAssignmentExport={{ resourceId: "media_id", download: mediaApi.exportAudioCollectionAssignmentsCsv }}
                onViewCustom={handleView}
                viewRequiresSingle={false}
                hideView={!canReadMedia}
                isViewDisabled={(selectedRows) =>
                    !canReadMedia || selectedRows.size === 0 || selectedRowsContainMetadata(selectedRows)
                }
                addDropdownItems={addDropdownItems}
                addDisabled={!currentCollectionId || currentCollectionId === 'all'}
                addDisabledTooltip="Before uploading media, please select a collection in the top-left drop-down menu."
                canAdd={canWriteMedia}
                canEditRecord={(record) => rowCan(record, "edit")}
                canDeleteRecord={(record) => rowCan(record, "delete")}
            />

            <AudioMetadataDrawer open={metadataMediaId != null} mediaId={metadataMediaId} projectId={currentProjectId ? Number(currentProjectId) : null} onClose={() => setMetadataMediaId(null)} />
            <ResampleAudioDrawer
                open={resampleMediaIds.length > 0}
                mediaIds={resampleMediaIds}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                maxTargetSamplingRate={Math.min(...rows
                    .filter((row) => resampleMediaIds.includes(Number(row.media_id)))
                    .map((row) => Number(row.sampling_rate_hz))
                    .filter(Number.isFinite))}
                selectedAudioCodecs={rows
                    .filter((row) => resampleMediaIds.includes(Number(row.media_id)))
                    .map((row) => row.audio_setting?.codec)}
                onClose={() => setResampleMediaIds([])}
                onSubmitted={(queueId) => { void refreshAfterMediaProcessing(queueId) }}
            />

            <UploadAudioDrawer
                open={uploadQueue.drawerOpen}
                initialFiles={uploadQueue.queueFiles}
                batchId={uploadQueue.batchId}
                siteOptions={siteOptions}
                licenseOptions={licenseOptions}
                sensorOptions={sensorOptions}
                userOptions={creatorOptions}
                currentUserId={currentUserId}
                onClose={uploadQueue.reset}
                onAddMoreFiles={() => audioInputRef.current?.click()}
                onRetry={uploadQueue.retryUpload}
                onSave={async (_files, formData) => {
                    const collId = currentCollectionId && currentCollectionId !== 'all'
                        ? Number(currentCollectionId)
                        : null
                    if (!collId) {
                        message.warning('Please select a specific collection before saving.')
                        return false
                    }
                    const fileUploadIds = _files
                        .filter(f => f.status === 'done' && f.file_upload_id)
                        .map(f => f.file_upload_id!)
                    if (fileUploadIds.length === 0) {
                        message.warning('No validated audio files are ready to save.')
                        return false
                    }
                    try {
                        const createMediaParams = currentProjectId
                            ? { project_id: Number(currentProjectId) }
                            : undefined
                        const filenamePrefixRaw = formData.sound_name_prefix
                        const filenamePrefix = typeof filenamePrefixRaw === "string"
                            ? filenamePrefixRaw.trim()
                            : ""
                        const response = await mediaApi.createMedia({
                            collection_id: collId,
                            file_upload_ids: fileUploadIds,
                            filename_prefix: filenamePrefix || undefined,
                            date_time: formData.date_time,
                            date_from_filename: formData.dateFromFilename ?? false,
                            site_id: formData.site_id,
                            sensor_id: formData.sensor_id,
                            creator_id: formData.creator_id,
                            license_id: formData.license_id,
                            medium: formData.medium,
                            media_type: 'audio',
                            recording_gain_db: formData.gain != null && String(formData.gain).trim() !== ""
                                ? Number(formData.gain)
                                : undefined,
                            duty_cycle_recording: formData.duty_cycle_recording ? Number(formData.duty_cycle_recording) : undefined,
                            duty_cycle_period: formData.duty_cycle_period ? Number(formData.duty_cycle_period) : undefined,
                            note: formData.note,
                            doi: formData.doi,
                            target_sampling_rate_hz: formData.resampleEnabled ? formData.target_sampling_rate_hz : undefined,
                        }, createMediaParams)
                        const queueId = response.data?.queue_id
                        message.success("Audio upload submitted. Processing will continue in the background.")
                        uploadQueue.reset()
                        refresh()
                        if (queueId) {
                            void refreshAfterMediaProcessing(queueId)
                        }
                        return true
                    } catch (err) {
                        console.error('[createMedia] failed:', err)
                        return false
                    }
                }}
            />

            <EditMediaDrawer
                open={editDrawerOpen}
                mediaId={editMediaId}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                siteOptions={siteOptions}
                licenseOptions={licenseOptions}
                sensorOptions={sensorOptions}
                userOptions={creatorOptions}
                creatorsLoading={creatorsLoading}
                onClose={() => { setEditDrawerOpen(false); setEditMediaId(null); }}
                onSuccess={refresh}
            />

            <BatchEditMediaDrawer
                open={batchEditMediaIds.length > 0}
                mediaType="audio"
                projectId={currentProjectId ? Number(currentProjectId) : null}
                mediaIds={batchEditMediaIds}
                records={batchEditRecords}
                siteOptions={siteOptions}
                licenseOptions={licenseOptions}
                sensorOptions={sensorOptions}
                userOptions={creatorOptions}
                creatorsLoading={creatorsLoading}
                onClose={() => {
                    setBatchEditMediaIds([])
                    setBatchEditRecords([])
                }}
                onSuccess={refresh}
            />

            <LinkItemToCollectionsDrawer
                open={linkDrawerOpen}
                mediaId={linkMediaIds[0] ?? null}
                mediaIds={linkMediaIds}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                onClose={() => { setLinkDrawerOpen(false); setLinkMediaIds([]); }}
                onSuccess={refresh}
            />

            <SetLabelsDrawer
                open={labelDrawerOpen}
                mediaId={labelMediaIds[0] ?? null}
                mediaIds={labelMediaIds}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                onClose={() => { setLabelDrawerOpen(false); setLabelMediaIds([]); }}
                onSuccess={() => {
                    refresh()
                }}
            />

            <AssignTasksDrawer
                open={assignDrawerOpen}
                mediaId={assignMediaIds[0] ?? null}
                mediaIds={assignMediaIds}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                onClose={() => { setAssignDrawerOpen(false); setAssignMediaIds([]); }}
                onSuccess={refresh}
            />

            <RunAIModelsDrawer
                open={runAIDrawerOpen}
                mediaId={runAIMediaIds[0] ?? null}
                mediaIds={runAIMediaIds}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                onClose={() => { setRunAIDrawerOpen(false); setRunAIMediaIds([]); }}
                onSuccess={refresh}
            />

            <AcousticIndicesDrawer
                open={idxDrawerOpen}
                mediaId={idxMediaIds[0] ?? null}
                mediaIds={idxMediaIds}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                onClose={() => { setIdxDrawerOpen(false); setIdxMediaIds([]); }}
                onSuccess={refresh}
            />

            <AcousticAnalysisDrawer
                open={acousticAnalysisDrawerOpen}
                mediaIds={acousticAnalysisMediaIds}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                maxFrequencyHint={(() => {
                    const nyquists = acousticAnalysisMediaIds
                        .map((id) => findKnownRow(id) ?? rows.find((row) => Number(row.media_id) === id))
                        .filter((row): row is RowData => Boolean(row))
                        .map((row) => Number(row.sampling_rate_hz) / 2)
                        .filter((nyq) => Number.isFinite(nyq) && nyq > 2)
                    return nyquists.length > 0 ? Math.min(...nyquists) : null
                })()}
                onClose={() => { setAcousticAnalysisDrawerOpen(false); setAcousticAnalysisMediaIds([]); }}
                onSuccess={refresh}
            />

            <ConfirmDialog {...deletion.dialog} />

            <ConfirmDialog
                open={downloadConfirmOpen}
                onClose={() => setDownloadConfirmOpen(false)}
                title="Download Audio Files"
                message={`You have selected ${pendingDownloadIds.length} audio files to download. Continue?`}
                confirmLabel="Download"
                cancelLabel="Cancel"
                onConfirm={() => {
                    setDownloadConfirmOpen(false)
                    if (currentProjectId) {
                        void runDownloadBatch(pendingDownloadIds, Number(currentProjectId))
                    }
                }}
            />
        </>
    )
}
