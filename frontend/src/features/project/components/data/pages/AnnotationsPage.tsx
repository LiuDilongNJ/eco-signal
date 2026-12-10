import { Button as ESButton } from "@/components/ui"
/**
 * AnnotationsPage - Annotations 数据页面
 */

import { useState, useCallback, useMemo } from "react"
import { DataPageLayout } from "../DataPageLayout"
import type { ColumnDef, FormFieldDef, RowData, TableState } from "../DataPageLayout"
import { collectAllPages } from "../headerSelectStep"
import { createUuidColumn } from "../uuidColumn"
import { message } from "@/components/ui"
import { annotationsApi } from "../../../../../api/endpoints/annotations"
import { useProjectStore } from "../../../stores/useProjectStore"
import { ScanLine, ListChecks } from "lucide-react"
import { AssignTasksDrawer } from "../../modals/AssignTasksDrawer"
import { AnnotationFormDrawer } from "../../modals/AnnotationFormDrawer"
import { BatchEditAnnotationDrawer, type BatchEditAnnotationRecord } from "../../modals/BatchEditAnnotationDrawer"
import { extractBatchTargets } from "../../modals/batchEditUtils"
import { ConfirmDialog } from "../../modals/ConfirmDialog"
import { ModelRunDetailModal } from "../../modals/ModelRunDetailModal"
import { useAnnotationDeletionConfirmation } from "../../modals/useAnnotationDeletionConfirmation"
import { downloadFile } from "@/utils/download"
import { useTableFetchScheduler } from "@/hooks/useTableFetchScheduler"
import { usePermissions } from "@/hooks/usePermissions"
import { rowCan, selectionCan } from "../rowCapabilities"

function buildAnnotationColumns(onOpenModelRun: (modelRunId: number) => void): ColumnDef[] {
    return [
        { key: "annotation_id", label: "ID", type: "number", width: "80px", sortable: true, filterable: true },
        createUuidColumn(),
        { key: "media_name", label: "Media Name", type: "text", width: "180px", sortable: true, filterable: true },
        { key: "media_type", label: "Media Type", type: "text", width: "150px", sortable: true, filterable: true },
        { key: "object_type", label: "Object Type", type: "text", width: "130px", sortable: true, filterable: true },
        { key: "min_x", label: "Min X", type: "number", width: "130px", sortable: true, filterable: true, filterType: "numberRange" },
        { key: "max_x", label: "Max X", type: "number", width: "130px", sortable: true, filterable: true, filterType: "numberRange" },
        { key: "min_y", label: "Min Y", type: "number", width: "130px", sortable: true, filterable: true, filterType: "numberRange" },
        { key: "max_y", label: "Max Y", type: "number", width: "130px", sortable: true, filterable: true, filterType: "numberRange" },
        { key: "creator_type", label: "Creator Type", type: "text", width: "130px", sortable: true, filterable: true },
        {
            key: "model_run_id",
            label: "Model Run ID",
            type: "number",
            width: "130px",
            sortable: true,
            filterable: true,
            renderCell: (value) =>
                value != null ? (
                    <ESButton
                        appearance="unstyled"
                        className="model-run-link-btn"
                        onClick={() => onOpenModelRun(Number(value))}
                    >
                        {`#${String(value)}`}
                    </ESButton>
                ) : (
                    "—"
                ),
        },
        { key: "soundscape_component", label: "Soundscape", type: "text", width: "130px", sortable: true, filterable: true },
        { key: "sound_type", label: "Sound Type", type: "text", width: "130px", sortable: true, filterable: true },
        { key: "taxon_name", label: "Taxon", type: "text", width: "130px", sortable: true, filterable: true },
        { key: "animal_sound_type", label: "Animal Sound", type: "text", width: "140px", sortable: true, filterable: true },
        { key: "confidence", label: "Confidence", type: "number", width: "120px", sortable: true, filterable: true, filterType: "numberRange" },
        { key: "uncertain", label: "Uncertain", type: "boolean", width: "110px", sortable: true, filterable: true },
        { key: "sound_distance_m", label: "Distance (m)", type: "number", width: "130px", sortable: true, filterable: true, filterType: "numberRange" },
        { key: "distance_not_estimable", label: "Not Estimable", type: "badge", width: "140px", sortable: true, filterable: true, filterOptions: ["True", "False"] },
        { key: "individual_num", label: "Indiv. Num", type: "number", width: "110px", sortable: true, filterable: true, filterType: "numberRange" },
        { key: "reference", label: "Reference", type: "badge", width: "140px", sortable: true, filterable: true, filterOptions: ["True", "False"] },
        { key: "comments", label: "Comments", type: "text", width: "180px", maxWidth: "180px", sortable: true, filterable: true },
        { key: "creator_name", label: "Creator", type: "text", width: "140px", sortable: true, filterable: true },
        { key: "creation_date", label: "Created", type: "date", width: "160px", sortable: true, filterable: true, filterType: "dateRange" },
    ]
}

function openAnnotationViewTab(projectId: number, mediaId: number, annotationId: number) {
    window.open(
        `/dashboard/${projectId}/media/${mediaId}?annotation_id=${encodeURIComponent(String(annotationId))}`,
        `eco-annotation-view-${annotationId}`,
        "noopener,noreferrer",
    )
}

const FORM_FIELDS: FormFieldDef[] = [
    { key: "min_x", label: "Min X", type: "number" },
    { key: "max_x", label: "Max X", type: "number" },
    { key: "min_y", label: "Min Y", type: "number" },
    { key: "max_y", label: "Max Y", type: "number" },
    { key: "object_type", label: "Object Type", type: "select", options: ["Organism", "Other"] },
    { key: "soundscape", label: "Soundscape", type: "select" },
    { key: "sound_type", label: "Sound Type", type: "select" },
    { key: "taxon", label: "Taxon", type: "select" },
    { key: "uncertain", label: "Uncertain", type: "select", options: ["True", "False"] },
    { key: "animal_sound", label: "Animal Sound", type: "select" },
    { key: "distance_m", label: "Distance (m)", type: "number" },
    { key: "individual_num", label: "Indiv. Num", type: "number" },
    { key: "reference", label: "Reference", type: "select", options: ["True", "False"] },
    { key: "comments", label: "Comments", type: "textarea" },
]

/** 列表/导出共用：列 key 已与后端参数名一致，仅处理类型转换与日期区间拆分 */
function applyAnnotationFilters(params: Record<string, unknown>, filters: Record<string, unknown>) {
    Object.entries(filters).forEach(([k, v]) => {
        if (v === "" || v === null || v === undefined) return
        if (k === "annotation_id" || k === "model_run_id") {
            const parsed = Number(v)
            if (Number.isFinite(parsed)) {
                params[k] = parsed
            }
        } else if (k === "creation_date") {
            const [start, end] = String(v).split(",")
            if (start) params.creation_date_from = start
            if (end) params.creation_date_to = end
        } else if (k === "distance_not_estimable" || k === "reference") {
            params[k] = String(v).toLowerCase() === "true"
        } else {
            params[k] = String(v).trim()
        }
    })
}

export function AnnotationsPage() {
    const [rows, setRows] = useState<RowData[]>([])
    const [totalRows, setTotalRows] = useState(0)
    const [loading, setLoading] = useState(true)
    const currentProjectId = useProjectStore(s => s.currentProjectId)
    const currentCollectionId = useProjectStore(s => s.currentCollectionId)
    const deletion = useAnnotationDeletionConfirmation(currentProjectId ? Number(currentProjectId) : null, currentCollectionId)
    const { can } = usePermissions(currentProjectId, currentCollectionId)
    const canWriteAnnotation = can("annotation:write")
    const canImportAnnotations = canWriteAnnotation || can("annotation:write_own")
    const canReadMedia = can("media:read")

    // Assignment drawer state for batch annotation tasks across one or more media files
    const [assignTasksOpen, setAssignTasksOpen] = useState(false)
    const [assignMediaIds, setAssignMediaIds] = useState<number[]>([])
    const [assignAnnotationIds, setAssignAnnotationIds] = useState<number[] | undefined>(undefined)

    // Edit drawer state
    const [editDrawerOpen, setEditDrawerOpen] = useState(false)
    const [editData, setEditData] = useState<Record<string, any>>({})
    const [editId, setEditId] = useState<number | null>(null)
    const [batchEditIds, setBatchEditIds] = useState<number[]>([])
    const [batchEditRecords, setBatchEditRecords] = useState<BatchEditAnnotationRecord[]>([])
    const [submitting, setSubmitting] = useState(false)
    const [tableState, setTableState] = useState<TableState | null>(null)
    const [selectedModelRunId, setSelectedModelRunId] = useState<number | null>(null)

    const columns = useMemo(() => buildAnnotationColumns(setSelectedModelRunId), [])

    const queryAnnotations = useCallback(async (state: TableState) => {
        const params: any = {
            page: state.page,
            page_size: state.pageSize,
        }

        if (state.sortKey) {
            params.order_by = state.sortKey
            params.order_dir = state.sortDir || "asc"
        }

        applyAnnotationFilters(params, state.filters)

        if (currentProjectId) {
            params.project_id = Number(currentProjectId)
        }
        if (currentCollectionId && currentCollectionId !== 'all') {
            params.collection_id = Number(currentCollectionId)
        }

        const res = await annotationsApi.getList(params)
        const data = res?.data ?? []
        return {
            rows: data.map((a: any) => ({
                ...a,
                creator_name: a.creator_name ?? String(a.creator_id ?? ""),
                media_name: a.media_name || "",
                media_type: a.media_type ?? "",
                taxon_name: a.taxon_scientific_name ?? a.taxon_common_name ?? "",
                distance_not_estimable:
                    a.distance_not_estimable === true
                        ? "True"
                        : a.distance_not_estimable === false
                          ? "False"
                          : "",
                reference:
                    a.reference === true
                        ? "True"
                        : a.reference === false
                          ? "False"
                          : "",
            })) as RowData[],
            total: res?.page_info?.total ?? data.length,
        }
    }, [currentProjectId, currentCollectionId])

    const fetchTableData = useCallback(async (state: TableState) => {
        setLoading(true)
        try {
            const { rows: nextRows, total } = await queryAnnotations(state)
            setRows(nextRows)
            setTotalRows(total)
        } catch (error) {
            console.error("Failed to fetch annotations:", error)
            message.error("Failed to load annotations")
        } finally {
            setLoading(false)
        }
    }, [queryAnnotations])

    const loadAllMatchingRows = useCallback((state: TableState) => {
        return collectAllPages(state.pageSize, (page, pageSize) => queryAnnotations({ ...state, page, pageSize }))
    }, [queryAnnotations])

    const scheduleTableFetch = useTableFetchScheduler(fetchTableData)

    const handleTableChange = useCallback((state: TableState) => {
        setTableState(state)
        scheduleTableFetch(state)
    }, [scheduleTableFetch])

    const handleEdit = async (selectedRowKeys: any[], selectedRecords?: RowData[]) => {
        if (!currentProjectId) {
            message.warning("Please select a project first")
            return
        }
        if (selectedRowKeys.length === 1) {
            const id = selectedRowKeys[0] as number
            try {
                const res = await annotationsApi.getById(id, Number(currentProjectId))
                if (res) {
                    setEditId(id)
                    setEditData({
                        ...res,
                        soundscape: res.soundscape_component,
                        object_type: res.object_type,
                        sound_type: res.sound_id == null ? undefined : String(res.sound_id),
                        taxon: res.taxon_id,
                        animal_sound: res.animal_sound_type,
                        reference: res.reference === true,
                        uncertain: res.uncertain === true,
                        distance_not_estimable: res.distance_not_estimable === true,
                        distance_m: res.sound_distance_m,
                        individual_num: res.individual_num,
                    })
                    setEditDrawerOpen(true)
                }
            } catch (err: any) {
                console.error("Failed to fetch annotation details", err)
                message.error("Failed to load details")
            }
        } else if (selectedRowKeys.length > 1) {
            const { ids, records } = extractBatchTargets(selectedRowKeys, selectedRecords ?? rows, "annotation_id")
            setBatchEditIds(ids)
            setBatchEditRecords(records as unknown as BatchEditAnnotationRecord[])
        } else {
            message.warning("Please select an annotation to edit")
        }
    }

    const handleSubmit = async (values: Record<string, any>) => {
        if (!editId || !currentProjectId) return
        setSubmitting(true)
        try {
            const payload: any = {}
            if (values.min_x !== undefined) payload.min_x = Number(values.min_x)
            if (values.max_x !== undefined) payload.max_x = Number(values.max_x)
            if (values.min_y !== undefined) payload.min_y = Number(values.min_y)
            if (values.max_y !== undefined) payload.max_y = Number(values.max_y)
            payload.confidence = values.confidence === undefined ? null : Number(values.confidence)
            const distanceRaw = values.distance_m
            const hasDistance =
                distanceRaw !== undefined &&
                distanceRaw !== null &&
                String(distanceRaw).trim() !== ""
            if (hasDistance) {
                payload.sound_distance_m = Number(distanceRaw)
                payload.distance_not_estimable = false
            } else {
                payload.sound_distance_m = null
                if (values.distance_not_estimable === true || values.distance_not_estimable === "True") {
                    payload.distance_not_estimable = true
                } else if (values.distance_not_estimable === false || values.distance_not_estimable === "False") {
                    payload.distance_not_estimable = false
                } else {
                    payload.distance_not_estimable = null
                }
            }
            payload.individual_num = values.individual_num === undefined ? null : Number(values.individual_num)
            payload.comments = values.comments ?? null
            payload.sound_id = values.sound_type === undefined ? null : Number(values.sound_type)
            payload.object_type = values.object_type ? String(values.object_type).toLowerCase() : null
            payload.taxon_id = values.taxon === undefined ? null : (values.taxon ? Number(values.taxon) : null)
            payload.animal_sound_type = values.animal_sound ?? null
            
            if (typeof values.reference === "boolean") payload.reference = values.reference
            else if (values.reference === "True") payload.reference = true
            else if (values.reference === "False") payload.reference = false
            else payload.reference = null

            if (typeof values.uncertain === "boolean") payload.uncertain = values.uncertain
            else if (values.uncertain === "True") payload.uncertain = true
            else if (values.uncertain === "False") payload.uncertain = false
            else payload.uncertain = null

            await annotationsApi.update(editId, Number(currentProjectId), payload)
            message.success("Annotation updated successfully")
            setEditDrawerOpen(false)
            if (tableState) {
                handleTableChange(tableState)
            }
        } catch (err: any) {
            console.error("Failed to update annotation", err)
            message.error(err.message || "Failed to update annotation")
        } finally {
            setSubmitting(false)
        }
    }

    const handleDelete = async (annotationIds: number[], projectId: number) => {
        const hide = message.loading(`Deleting ${annotationIds.length} annotation(s)...`, 0)
        try {
            const CHUNK_SIZE = 1000
            let successCount = 0
            for (let i = 0; i < annotationIds.length; i += CHUNK_SIZE) {
                const chunk = annotationIds.slice(i, i + CHUNK_SIZE)
                const res = await annotationsApi.deleteBatch(chunk, projectId)
                successCount += res.deleted_count
            }
            message.success(`Successfully deleted ${successCount} annotation(s)`)
            if (tableState) {
                handleTableChange(tableState)
            }
        } catch (err: any) {
            console.error("Failed to delete annotations", err)
            message.error(err.message || "Failed to delete some annotations")
        } finally {
            hide()
        }
    }

    const handleExport = useCallback(async () => {
        try {
            setLoading(true)
            const params: any = {}
            if (tableState?.sortKey) {
                params.order_by = tableState.sortKey
                params.order_dir = tableState.sortDir || "asc"
            }
            if (tableState) {
                applyAnnotationFilters(params, tableState.filters)
            }

            if (currentProjectId) {
                params.project_id = Number(currentProjectId)
            }
            if (currentCollectionId && currentCollectionId !== 'all') {
                params.collection_id = Number(currentCollectionId)
            }

            const download = await annotationsApi.exportCsv(params)
            downloadFile(download)
        } catch (error: any) {
            console.error("Export error:", error)
            message.error(error?.message || "An error occurred while exporting")
        } finally {
            setLoading(false)
        }
    }, [tableState, currentProjectId, currentCollectionId])

    const handleView = useCallback((selectedRowKeys: unknown[], selectedRecords?: RowData[]) => {
        if (!canReadMedia) {
            message.warning("You do not have permission to view media files")
            return
        }
        if (selectedRowKeys.length === 0) {
            message.warning("Please select at least one annotation to view")
            return
        }
        if (!currentProjectId) {
            message.warning("Please select a project first")
            return
        }
        const projectId = Number(currentProjectId)
        let openedCount = 0
        let skippedCount = 0

        for (const key of selectedRowKeys) {
            const annotationId = Number(key)
            const source = selectedRecords ?? rows
            const row = source.find((r) => Number(r.annotation_id) === annotationId)
            const mediaId = row?.media_id != null ? Number(row.media_id) : NaN
            if (
                !row ||
                !Number.isFinite(annotationId) ||
                annotationId <= 0 ||
                !Number.isFinite(mediaId) ||
                mediaId <= 0
            ) {
                skippedCount += 1
                continue
            }
            openAnnotationViewTab(projectId, mediaId, annotationId)
            openedCount += 1
        }

        if (openedCount === 0) {
            message.warning("No viewable annotation selected")
        } else if (skippedCount > 0) {
            message.warning(`Skipped ${skippedCount} annotation(s) without associated media`)
        }
    }, [canReadMedia, currentProjectId, rows])

    return (
        <>
            <DataPageLayout
                title="Annotations"
                importConfig={{
                    endpoint: "/v1/annotations/imports",
                    resourceKey: "annotations",
                    variants: [
                        { key: "audio", label: "Audio Annotations", resourceKey: "audioAnnotations", fields: { media_type: "audio" } },
                        { key: "photo", label: "Photo Annotations", resourceKey: "photoAnnotations", fields: { media_type: "photo" } },
                    ],
                    importOnly: true,
                    fields: { project_id: currentProjectId, collection_id: currentCollectionId },
                    disabled: !canImportAnnotations || !currentProjectId || !currentCollectionId || currentCollectionId === "all",
                    disabledReason: canImportAnnotations
                        ? "Select a project and collection before importing annotations"
                        : "You do not have permission to import annotations",
                }}
                icon={ScanLine}
                columns={columns}
                rows={rows}
                formFields={FORM_FIELDS}
                loading={loading}
                serverSide={true}
                totalRows={totalRows}
                rowKey="annotation_id"
                onTableStateChange={handleTableChange}
                loadAllMatchingRows={loadAllMatchingRows}
                defaultSortKey="annotation_id"
                defaultSortDir="asc"
                allowMultiEdit={true}
                onEditCustom={handleEdit}
                onDeleteRequest={(keys) => void deletion.prepareDeletion(keys, handleDelete)}
                deleteRequestPending={deletion.pending}
                onExportCustom={handleExport}
                onViewCustom={handleView}
                viewRequiresSingle={false}
                hideView={!canReadMedia}
                hideAdd={true}
                canEditRecord={(record) => rowCan(record, "edit")}
                canDeleteRecord={(record) => rowCan(record, "delete")}
                renderCustomActions={(selectedRows, selectedRecords) => {
                    const selectedIds = Array.from(selectedRows).map((id) => Number(id))
                    const source = selectedRecords ?? rows
                    const selectedAnnotations = source.filter((row) => selectedIds.includes(Number(row.annotation_id)))
                    const mediaIds = Array.from(
                        new Set(
                            selectedAnnotations
                                .map((row) => Number(row.media_id))
                                .filter((id) => Number.isFinite(id) && id > 0),
                        ),
                    )
                    const hasAssignPermission = selectionCan(selectedRows, source, "annotation_id", "assign")
                    const canAssign = hasAssignPermission && selectedAnnotations.length > 0 && mediaIds.length > 0
                    const assignTooltip = selectedRows.size === 0
                        ? "Select at least one annotation to assign"
                        : !hasAssignPermission
                            ? "You do not have permission to assign tasks"
                            : mediaIds.length === 0
                                ? "Selected annotations are missing associated media"
                                : "Assign a task to the selected annotation rows"

                    return (
                        <ESButton appearance="unstyled"
                            className="data-btn"
                            title={assignTooltip}
                            disabled={!canAssign}
                            onClick={() => {
                                if (selectedAnnotations.length === 0) {
                                    message.warning("Please select at least one annotation")
                                    return
                                }
                                if (mediaIds.length === 0) {
                                    message.warning("Selected annotations are missing associated media")
                                    return
                                }
                                setAssignMediaIds(mediaIds)
                                setAssignAnnotationIds(
                                    selectedAnnotations
                                        .map((row) => Number(row.annotation_id))
                                        .filter((id) => Number.isFinite(id) && id > 0),
                                )
                                setAssignTasksOpen(true)
                            }}
                        >
                            <ListChecks size={14} /> Assignment
                        </ESButton>
                    )
                }}
            />
            <ConfirmDialog {...deletion.dialog} />
            {/* Assign Tasks Drawer */}
            <AssignTasksDrawer
                open={assignTasksOpen}
                mediaId={assignMediaIds[0] ?? null}
                mediaIds={assignMediaIds}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                annotationIds={assignAnnotationIds}
                onClose={() => {
                    setAssignTasksOpen(false)
                    setAssignMediaIds([])
                    setAssignAnnotationIds(undefined)
                }}
            />
            <AnnotationFormDrawer
                open={editDrawerOpen}
                mode="edit"
                fields={FORM_FIELDS}
                initialData={editData}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                submitting={submitting}
                onClose={() => setEditDrawerOpen(false)}
                onSubmit={handleSubmit}
            />
            <BatchEditAnnotationDrawer
                open={batchEditIds.length > 0}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                annotationIds={batchEditIds}
                records={batchEditRecords}
                onClose={() => {
                    setBatchEditIds([])
                    setBatchEditRecords([])
                }}
                onSuccess={() => {
                    if (tableState) handleTableChange(tableState)
                }}
            />
            <ModelRunDetailModal
                open={selectedModelRunId != null}
                modelRunId={selectedModelRunId}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                onClose={() => setSelectedModelRunId(null)}
            />
        </>
    )
}
