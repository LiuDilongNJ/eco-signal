/**
 * ModelLogsPage - Model Runs log page
 */

import { useCallback, useMemo, useState } from "react"
import { Trash2 } from "lucide-react"
import { Button, message } from "@/components/ui"
import { useTableFetchScheduler } from "@/hooks/useTableFetchScheduler"
import { downloadFile } from "@/utils/download"
import {
    formatModelRunDate,
    modelRunsApi,
    type ListModelRunsParams,
    type ModelRunAnnotationDeletionPreview,
    type ModelRunExportParams,
    type ModelRunPublic,
} from "../../../../../api/endpoints/modelRuns"
import { useProjectStore } from "../../../stores/useProjectStore"
import { ConfirmDialog } from "../../modals/ConfirmDialog"
import { ModelRunDetailModal } from "../../modals/ModelRunDetailModal"
import { ANALYSIS_ICONS } from "../../modals/utils/acousticAnalysisOptions"
import {
    DataPageLayout,
    type ColumnDef,
    type FormFieldDef,
    type RowData,
    type TableState,
} from "../DataPageLayout"
import { collectAllPages } from "../headerSelectStep"
import { rowCan, selectionCan } from "../rowCapabilities"

const FORM_FIELDS: FormFieldDef[] = []

const DATE_FILTER_KEYS = ["started_at", "ended_at", "created_at"] as const

function summarizeParameters(raw: unknown): string {
    if (!raw || typeof raw !== "object") return "—"
    const entries = Object.entries(raw as Record<string, unknown>)
    if (entries.length === 0) return "—"
    return entries
        .map(([key, value]) => {
            const strVal =
                value !== null && typeof value === "object"
                    ? JSON.stringify(value)
                    : String(value)
            return `${key}: ${strVal}`
        })
        .join(", ")
}

function applyModelRunFilters(params: ListModelRunsParams, filters: TableState["filters"]) {
    const writable = params as Record<string, string | number | undefined>
    Object.entries(filters).forEach(([key, rawValue]) => {
        if (rawValue === "" || rawValue === null || rawValue === undefined) return
        const value = String(rawValue)
        if ((DATE_FILTER_KEYS as readonly string[]).includes(key)) {
            const [from, to] = value.split(",")
            if (from) writable[`${key}_from`] = from
            if (to) writable[`${key}_to`] = to
            return
        }
        writable[key] = value
    })
}

export function ModelLogsPage() {
    const [runs, setRuns] = useState<ModelRunPublic[]>([])
    const [totalRows, setTotalRows] = useState(0)
    const [loading, setLoading] = useState(true)
    const [tableState, setTableState] = useState<TableState | null>(null)

    const [detailModalOpen, setDetailModalOpen] = useState(false)
    const [selectedRun, setSelectedRun] = useState<ModelRunPublic | null>(null)
    const [selectedRunId, setSelectedRunId] = useState<number | null>(null)

    const [previewPending, setPreviewPending] = useState(false)
    const [deleteAnnDialogOpen, setDeleteAnnDialogOpen] = useState(false)
    const [deleteAnnTargetIds, setDeleteAnnTargetIds] = useState<number[]>([])
    const [deleteAnnPreview, setDeleteAnnPreview] =
        useState<ModelRunAnnotationDeletionPreview | null>(null)

    const currentProjectId = useProjectStore((s) => s.currentProjectId)

    const openRunDetail = useCallback((run: ModelRunPublic) => {
        setSelectedRun(run)
        setSelectedRunId(run.model_run_id)
        setDetailModalOpen(true)
    }, [])

    const columns: ColumnDef[] = useMemo(
        () => [
            {
                key: "model_run_id",
                label: "ID",
                type: "number",
                width: "90px",
                sortable: true,
                filterable: true,
                renderCell: (value, record) => (
                    <Button
                        appearance="unstyled"
                        className="model-run-link-btn"
                        onClick={() => openRunDetail(record as ModelRunPublic)}
                    >
                        {`#${String(value)}`}
                    </Button>
                ),
            },
            { key: "model_name", label: "Model", type: "text", width: "170px", sortable: true, filterable: true },
            { key: "model_version", label: "Version", type: "text", width: "110px", sortable: true, filterable: true },
            {
                key: "status",
                label: "Status",
                type: "badge",
                badgeSemantic: "queue",
                width: "120px",
                sortable: true,
                filterable: true,
                filterOptions: ["pending", "running", "completed", "error", "cancelled"],
            },
            { key: "username", label: "User", type: "text", width: "130px", sortable: true, filterable: true },
            {
                key: "media_count",
                label: "Media",
                type: "number",
                width: "110px",
                sortable: true,
                filterable: true,
                filterType: "numberRange",
            },
            {
                key: "annotation_count",
                label: "Annotations",
                type: "number",
                width: "130px",
                sortable: true,
                filterable: true,
                filterType: "numberRange",
            },
            {
                key: "queue_id",
                label: "Queue ID",
                type: "number",
                width: "110px",
                sortable: true,
                filterable: true,
                renderCell: (value) => (value != null ? `#${String(value)}` : "—"),
            },
            {
                key: "parameters",
                label: "Parameters",
                type: "text",
                width: "240px",
                sortable: false,
                filterable: true,
                renderCell: (value, record) => (
                    <Button
                        appearance="unstyled"
                        className="model-run-link-btn"
                        title="View parameters"
                        onClick={() => openRunDetail(record as ModelRunPublic)}
                    >
                        {summarizeParameters(value)}
                    </Button>
                ),
            },
            {
                key: "started_at",
                label: "Started At",
                type: "date",
                width: "170px",
                sortable: true,
                filterable: true,
                filterType: "dateRange",
                renderCell: (value) => formatModelRunDate(value as string | null) || "—",
            },
            {
                key: "ended_at",
                label: "Ended At",
                type: "date",
                width: "170px",
                sortable: true,
                filterable: true,
                filterType: "dateRange",
                renderCell: (value) => formatModelRunDate(value as string | null) || "—",
            },
            {
                key: "created_at",
                label: "Created At",
                type: "date",
                width: "170px",
                sortable: true,
                filterable: true,
                filterType: "dateRange",
                renderCell: (value) => formatModelRunDate(value as string | null) || "—",
            },
            { key: "error", label: "Error", type: "text", width: "200px", sortable: true, filterable: true },
        ],
        [openRunDetail],
    )

    const rows: RowData[] = useMemo(() => runs as unknown as RowData[], [runs])

    const queryModelRuns = useCallback(async (state: TableState) => {
        const params: ListModelRunsParams = {
            page: state.page,
            page_size: state.pageSize,
        }
        if (currentProjectId) params.project_id = Number(currentProjectId)
        if (state.sortKey) {
            params.order_by = state.sortKey
            params.order_dir = state.sortDir || "asc"
        }
        applyModelRunFilters(params, state.filters)
        const res = await modelRunsApi.getList(params)
        if (res.code !== 0) {
            throw new Error(res.message || "Failed to load model runs")
        }
        const list = res.data ?? []
        return {
            rows: list as unknown as RowData[],
            total: res.page_info?.total ?? list.length,
        }
    }, [currentProjectId])

    const fetchTableData = useCallback(async (state: TableState) => {
        setLoading(true)
        try {
            const { rows: nextRows, total } = await queryModelRuns(state)
            setRuns(nextRows as unknown as ModelRunPublic[])
            setTotalRows(total)
        } catch (error) {
            console.error("Failed to fetch model runs:", error)
            message.error("Failed to load model runs")
            setRuns([])
            setTotalRows(0)
        } finally {
            setLoading(false)
        }
    }, [queryModelRuns])

    const loadAllMatchingRows = useCallback((state: TableState) => {
        return collectAllPages(state.pageSize, (page, pageSize) => queryModelRuns({ ...state, page, pageSize }))
    }, [queryModelRuns])

    const scheduleTableFetch = useTableFetchScheduler(fetchTableData)

    const handleTableChange = useCallback(
        (state: TableState) => {
            setTableState(state)
            scheduleTableFetch(state)
        },
        [scheduleTableFetch],
    )

    const handleExport = useCallback(async () => {
        if (!tableState) {
            message.warning("Table is not ready yet.")
            return
        }
        const hide = message.loading("Exporting model logs…", 0)
        try {
            const params: ModelRunExportParams = {}
            if (currentProjectId) {
                params.project_id = Number(currentProjectId)
            }
            if (tableState.sortKey) {
                params.order_by = tableState.sortKey
                params.order_dir = tableState.sortDir || "asc"
            }
            const download = await modelRunsApi.exportCsv(params)
            downloadFile(download)
            message.success("Export successful")
        } catch (error: unknown) {
            console.error("Export error:", error)
            message.error(error instanceof Error ? error.message : "An error occurred while exporting")
        } finally {
            hide()
        }
    }, [currentProjectId, tableState])

    const handleDeleteRuns = useCallback(
        async (selectedRowKeys: unknown[]) => {
            const runIds = Array.from(
                new Set(
                    selectedRowKeys
                        .map((k) => Number(k))
                        .filter((id) => Number.isFinite(id) && id > 0),
                ),
            )
            if (runIds.length === 0) return

            const hide = message.loading(`Deleting ${runIds.length} model run(s)...`, 0)
            try {
                const projectId = currentProjectId ? Number(currentProjectId) : undefined
                const result = await modelRunsApi.deleteBatch(runIds, projectId)
                if (result.deleted_ids.length > 0) {
                    message.success(`Deleted ${result.deleted_ids.length} model run(s)`)
                }
                if (result.blocked_ids.length > 0) {
                    const firstReason = Object.values(result.blocked_reasons ?? {})[0]
                    message.warning(
                        firstReason ||
                            `${result.blocked_ids.length} model run(s) cannot be deleted while linked annotations exist.`,
                    )
                }
                if (result.unavailable_ids.length > 0) {
                    message.error(
                        `${result.unavailable_ids.length} model run(s) are unavailable or unauthorized.`,
                    )
                }
                if (tableState) {
                    handleTableChange(tableState)
                }
            } catch (error: unknown) {
                console.error("Failed to delete model runs:", error)
                message.error(error instanceof Error ? error.message : "Failed to delete model runs")
            } finally {
                hide()
            }
        },
        [currentProjectId, handleTableChange, tableState],
    )

    const handleOpenDeleteAnnotations = useCallback(
        async (selectedIds: number[]) => {
            if (!currentProjectId || selectedIds.length === 0) return
            setPreviewPending(true)
            try {
                const preview = await modelRunsApi.previewAnnotationDeletion(
                    selectedIds,
                    Number(currentProjectId),
                )
                setDeleteAnnTargetIds(selectedIds)
                setDeleteAnnPreview(preview)
                setDeleteAnnDialogOpen(true)
            } catch (error: unknown) {
                console.error("Failed to preview model run annotation deletion:", error)
                message.error(
                    error instanceof Error
                        ? error.message
                        : "Failed to check linked annotations for deletion",
                )
            } finally {
                setPreviewPending(false)
            }
        },
        [currentProjectId],
    )

    const handleConfirmDeleteAnnotations = useCallback(async () => {
        if (!currentProjectId || deleteAnnTargetIds.length === 0) return
        const projectId = Number(currentProjectId)
        const hide = message.loading("Deleting annotations from selected model run(s)...", 0)
        try {
            let totalDeleted = 0
            for (const runId of deleteAnnTargetIds) {
                const res = await modelRunsApi.deleteAnnotations(runId, projectId)
                totalDeleted += res.deleted_count ?? 0
            }
            message.success(`Deleted ${totalDeleted} annotation(s)`)
            if (tableState) {
                handleTableChange(tableState)
            }
        } catch (error: unknown) {
            console.error("Failed to delete model run annotations:", error)
            message.error(
                error instanceof Error ? error.message : "Failed to delete model run annotations",
            )
        } finally {
            hide()
        }
    }, [currentProjectId, deleteAnnTargetIds, handleTableChange, tableState])

    const handleViewSelected = useCallback(
        (selectedKeys: unknown[], selectedRecords?: RowData[]) => {
            if (selectedKeys.length !== 1) return
            const targetId = Number(selectedKeys[0])
            const found = (selectedRecords as ModelRunPublic[] | undefined)?.find((r) => r.model_run_id === targetId)
                ?? runs.find((r) => r.model_run_id === targetId)
            if (found) {
                openRunDetail(found)
            }
        },
        [openRunDetail, runs],
    )

    const deletionConfirmMessage = deleteAnnPreview
        ? `This will permanently delete ${deleteAnnPreview.annotation_count} annotation(s)` +
          (deleteAnnPreview.review_count > 0 || deleteAnnPreview.task_count > 0
              ? ` along with ${deleteAnnPreview.review_count} review(s) and ${deleteAnnPreview.task_count} task(s)`
              : "") +
          ` produced by ${deleteAnnTargetIds.length} model run(s). Continue?`
        : "Delete all annotations produced by the selected model run(s)?"

    return (
        <>
            <DataPageLayout
                title="Model Logs"
                icon={ANALYSIS_ICONS.aiModels}
                columns={columns}
                rows={rows}
                formFields={FORM_FIELDS}
                loading={loading}
                serverSide={true}
                totalRows={totalRows}
                rowKey="model_run_id"
                onTableStateChange={handleTableChange}
                loadAllMatchingRows={loadAllMatchingRows}
                defaultSortKey="model_run_id"
                defaultSortDir="asc"
                hideAdd={true}
                hideEdit={true}
                viewRequiresSingle={true}
                onViewCustom={handleViewSelected}
                onRowDoubleClickCustom={(record) => openRunDetail(record as ModelRunPublic)}
                onDeleteCustom={handleDeleteRuns}
                canDeleteRecord={(record) => rowCan(record, "delete")}
                onExportCustom={handleExport}
                renderCustomActions={(selectedRows, selectedRecords) => {
                    const selectedIds = Array.from(selectedRows)
                        .map((k) => Number(k))
                        .filter((id) => Number.isFinite(id) && id > 0)
                    const source = (selectedRecords as ModelRunPublic[] | undefined) ?? runs
                    const selectedRuns = source.filter((r) => selectedIds.includes(r.model_run_id))
                    const hasLinkedAnnotations = selectedRuns.some((r) => r.annotation_count > 0)
                    const hasDeleteAnnPermission = selectionCan(
                        selectedRows,
                        source as unknown as RowData[],
                        "model_run_id",
                        "delete_annotations",
                    )
                    const runIdsWithAnnotations = selectedRuns
                        .filter((r) => r.annotation_count > 0)
                        .map((r) => r.model_run_id)
                    const canDeleteAnnotations =
                        Boolean(currentProjectId) &&
                        selectedIds.length > 0 &&
                        hasLinkedAnnotations &&
                        hasDeleteAnnPermission &&
                        !previewPending

                    const tooltip = !currentProjectId
                        ? "Select a project first"
                        : selectedIds.length === 0
                          ? "Select one or more model runs"
                          : !hasDeleteAnnPermission
                            ? "You do not have permission to delete annotations from these model runs"
                            : !hasLinkedAnnotations
                              ? "Selected model run(s) have no linked annotations"
                              : "Delete all annotations created by the selected model run(s)"

                    return (
                        <Button
                            appearance="unstyled"
                            className="data-btn"
                            title={tooltip}
                            disabled={!canDeleteAnnotations}
                            onClick={() => void handleOpenDeleteAnnotations(runIdsWithAnnotations)}
                        >
                            <Trash2 size={14} /> Delete Annotations
                        </Button>
                    )
                }}
            />

            <ModelRunDetailModal
                open={detailModalOpen}
                modelRunId={selectedRunId}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                initialRun={selectedRun}
                onClose={() => setDetailModalOpen(false)}
            />

            <ConfirmDialog
                open={deleteAnnDialogOpen}
                onClose={() => setDeleteAnnDialogOpen(false)}
                title="Delete Model Run Annotations"
                message={deletionConfirmMessage}
                confirmLabel="Delete Annotations"
                variant="danger"
                onConfirm={() => void handleConfirmDeleteAnnotations()}
            />
        </>
    )
}
