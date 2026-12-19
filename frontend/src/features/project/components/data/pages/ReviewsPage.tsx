import { useState, useCallback } from "react"
import { DataPageLayout } from "../DataPageLayout"
import type { ColumnDef, FormFieldDef, RowData, TableState } from "../DataPageLayout"
import { collectAllPages } from "../headerSelectStep"
import { message } from "@/components/ui"
import { reviewsApi, type ReviewsExportParams, type ReviewsListParams, type ReviewUpdatePayload } from "../../../../../api/endpoints/reviews"
import { useProjectStore } from "../../../stores/useProjectStore"
import { ClipboardCheck } from "lucide-react"
import { ReviewFormDrawer } from "../../modals/ReviewFormDrawer"
import { BatchEditReviewDrawer, type BatchEditReviewRecord } from "../../modals/BatchEditReviewDrawer"
import { downloadFile } from "@/utils/download"
import { useTableFetchScheduler } from "@/hooks/useTableFetchScheduler"
import { usePermissions } from "@/hooks/usePermissions"
import { rowCan } from "../rowCapabilities"

const COLUMNS: ColumnDef[] = [
    { key: "annotation_id", label: "Annotation ID", type: "number", width: "160px", sortable: true, filterable: true },
    { key: "media_name", label: "Media Name", type: "text", width: "180px", sortable: true, filterable: true },
    { key: "media_type", label: "Media Type", type: "text", width: "150px", sortable: true, filterable: true },
    { key: "reviewer_name", label: "Reviewer", type: "text", width: "160px", sortable: true, filterable: true },
    {
        key: "status_name",
        label: "Status",
        type: "badge",
        badgeSemantic: "review",
        width: "140px",
        sortable: true,
        filterable: true,
    },
    {
        key: "taxon_name",
        label: "Taxon",
        type: "text",
        width: "160px",
        sortable: true,
        filterable: true,
    },
    { key: "note", label: "Note", type: "text", width: "220px", sortable: true, filterable: true },
    { key: "creation_date", label: "Created", type: "date", width: "180px", sortable: true, filterable: true, filterType: "dateRange" },
]

const DEFAULT_STATUS_OPTIONS = [
    { label: "Accepted", value: 1 },
    { label: "Corrected", value: 2 },
    { label: "Rejected", value: 3 },
    { label: "Uncertain", value: 4 },
]

function openAnnotationViewTab(projectId: number, mediaId: number, annotationId: number) {
    window.open(
        `/dashboard/${projectId}/media/${mediaId}?annotation_id=${encodeURIComponent(String(annotationId))}`,
        `eco-annotation-view-${annotationId}`,
        "noopener,noreferrer",
    )
}

function applyReviewFilters(params: ReviewsListParams, filters: Record<string, unknown>) {
    Object.entries(filters).forEach(([k, v]) => {
        if (v === "" || v === null || v === undefined) return
        if (k === "creation_date") {
            const [start, end] = String(v).split(",")
            if (start) params.creation_date_from = start
            if (end) params.creation_date_to = end
        } else if (k === "annotation_id") {
            params.annotation_id = Number(v)
        } else if (k === "reviewer_name" || k === "status_name" || k === "taxon_name" || k === "media_type") {
            params[k] = String(v).trim()
        } else if (k === "media_name" || k === "note") {
            params[k] = String(v)
        }
    })
}

const FORM_FIELDS: FormFieldDef[] = [
    { key: "status", label: "Status", type: "select", options: DEFAULT_STATUS_OPTIONS.map((option) => option.label) },
    { key: "annotation_id", label: "Annotation ID", type: "text", readonly: true },
    { key: "taxon", label: "Taxon", type: "select" },
    { key: "media_name", label: "Media Name", type: "text", readonly: true },
    { key: "note", label: "Note", type: "textarea" },
    { key: "creation_date", label: "Created", type: "text", readonly: true },
]

export function ReviewsPage() {
    const [rows, setRows] = useState<RowData[]>([])
    const [totalRows, setTotalRows] = useState(0)
    const [loading, setLoading] = useState(true)
    const [tableState, setTableState] = useState<TableState | null>(null)

    const [editDrawerOpen, setEditDrawerOpen] = useState(false)
    const [editData, setEditData] = useState<Record<string, any>>({})
    const [submitting, setSubmitting] = useState(false)
    const [selectionResetKey, setSelectionResetKey] = useState(0)
    const [batchEditRecords, setBatchEditRecords] = useState<BatchEditReviewRecord[]>([])

    const currentProjectId = useProjectStore((s) => s.currentProjectId)
    const currentCollectionId = useProjectStore((s) => s.currentCollectionId)
    const { can } = usePermissions(currentProjectId, currentCollectionId)
    const canWriteReview = can("review:write")
    const canImportReviews = canWriteReview || can("review:write_own")
    const canReadMedia = can("media:read")

    const queryReviews = useCallback(async (state: TableState) => {
        if (!currentProjectId) return { rows: [] as RowData[], total: 0 }
        const params: ReviewsListParams = {
            project_id: Number(currentProjectId),
            page: state.page,
            page_size: state.pageSize,
        }
        if (state.sortKey) {
            params.order_by = state.sortKey
            params.order_dir = state.sortDir || "asc"
        }
        applyReviewFilters(params, state.filters)
        if (currentCollectionId && currentCollectionId !== "all") {
            params.collection_id = Number(currentCollectionId)
        }
        const res = await reviewsApi.getList(params)
        if (res.code !== 0) {
            throw new Error(res.message || "Failed to load reviews")
        }
        const data = res.data ?? []
        return {
            rows: data.map((r: any) => {
                const rid = r.review_id
                const id =
                    rid != null && Number.isFinite(Number(rid))
                        ? Number(rid)
                        : `${r.annotation_id}-${r.reviewer_id}`
                return {
                    ...r,
                    id,
                    media_id: r.media_id != null ? Number(r.media_id) : null,
                    media_name: r.media_name ?? "",
                    media_type: r.media_type ?? "",
                    note: r.note ?? "",
                    taxon_name: r.taxon_name ?? "",
                }
            }) as RowData[],
            total: res.page_info ? res.page_info.total : data.length,
        }
    }, [currentProjectId, currentCollectionId])

    const fetchTableData = useCallback(async (state: TableState) => {
        if (!currentProjectId) {
            setRows([])
            setTotalRows(0)
            setLoading(false)
            return
        }
        setLoading(true)
        try {
            const { rows: nextRows, total } = await queryReviews(state)
            setRows(nextRows)
            setTotalRows(total)
        } catch (error) {
            console.error("Failed to fetch reviews:", error)
            message.error("Failed to load reviews")
            setRows([])
            setTotalRows(0)
        } finally {
            setLoading(false)
        }
    }, [currentProjectId, queryReviews])

    const loadAllMatchingRows = useCallback((state: TableState) => {
        return collectAllPages(state.pageSize, (page, pageSize) => queryReviews({ ...state, page, pageSize }))
    }, [queryReviews])

    const scheduleTableFetch = useTableFetchScheduler(fetchTableData)

    const handleTableChange = useCallback((state: TableState) => {
        setTableState(state)
        scheduleTableFetch(state)
    }, [scheduleTableFetch])

    const handleEdit = (selectedRowKeys: any[], selectedRecords?: RowData[]) => {
        const source = selectedRecords ?? rows
        if (selectedRowKeys.length === 0) {
            message.warning("Please select a review to edit")
            return
        }
        if (selectedRowKeys.length > 1) {
            const keySet = new Set(selectedRowKeys.map((k) => String(k)))
            const chosen = source.filter((r) => keySet.has(String(r.id)))
            setBatchEditRecords(chosen as unknown as BatchEditReviewRecord[])
            return
        }
        const id = selectedRowKeys[0]
        const row = source.find((r) => r.id === id)
        if (row) {
            let statusStr = "Uncertain"
            const sName = String(row.status_name || "").toLowerCase()
            if (sName.includes("accept")) statusStr = "Accepted"
            else if (sName.includes("reject")) statusStr = "Rejected"
            else if (sName.includes("correct") || sName.includes("revis")) statusStr = "Corrected"

            setEditData({
                ...row,
                status: statusStr,
                taxon: row.taxon_id || "",
            })
            setEditDrawerOpen(true)
        }
    }

    const handleSubmit = async (values: Record<string, any>) => {
        const annotationId = Number(editData.annotation_id)
        const reviewerId = Number(editData.reviewer_id)
        if (!annotationId || !reviewerId || !currentProjectId) return

        setSubmitting(true)

        let statusId = 4
        const s = String(values.status).toLowerCase()
        if (s.includes("accept")) statusId = 1
        else if (s.includes("correct") || s.includes("revis")) statusId = 2
        else if (s.includes("reject")) statusId = 3

        const payload: ReviewUpdatePayload = {}
        if (values.reviewer_id != null && values.reviewer_id !== reviewerId) {
            payload.reviewer_id = values.reviewer_id
        }
        if (values.status !== editData.status) payload.annotation_review_status_id = statusId
        if (values.note !== editData.note) payload.note = values.note || ""
        if (statusId === 2 && (values.taxon || null) !== (editData.taxon || null)) {
            payload.taxon_id = values.taxon ? Number(values.taxon) : null
        }

        try {
            await reviewsApi.update(annotationId, reviewerId, Number(currentProjectId), payload)
            message.success("Review updated successfully")
            setEditDrawerOpen(false)
            if (tableState) handleTableChange(tableState)
        } catch (error: any) {
            message.error(error.message || "Failed to update review")
        } finally {
            setSubmitting(false)
        }
    }

    const handleDelete = async (selectedRowKeys: any[], selectedRecords?: RowData[]) => {
        if (!selectedRowKeys || selectedRowKeys.length === 0) return
        if (!currentProjectId) {
            message.warning("Please select a project first")
            return
        }
        const hide = message.loading(`Deleting ${selectedRowKeys.length} review(s)...`, 0)
        let successCount = 0
        try {
            const source = selectedRecords ?? rows
            for (const key of selectedRowKeys) {
                const row = source.find((r) => r.id === key)
                if (row && row.annotation_id && row.reviewer_id) {
                    await reviewsApi.delete(Number(row.annotation_id), Number(row.reviewer_id), Number(currentProjectId))
                    successCount++
                }
            }
            message.success(`Successfully deleted ${successCount} review(s)`)
            if (tableState) handleTableChange(tableState)
        } catch (error: any) {
            console.error("Failed to delete reviews:", error)
            message.error(error.message || "Failed to delete some reviews")
        } finally {
            hide()
        }
    }

    const handleExport = useCallback(async () => {
        try {
            if (!currentProjectId) {
                message.warning("Please select a project first")
                return
            }
            setLoading(true)
            const params: ReviewsExportParams = { project_id: Number(currentProjectId) }
            if (tableState?.sortKey) {
                params.order_by = tableState.sortKey
                params.order_dir = tableState.sortDir || "asc"
            }

            if (tableState) {
                applyReviewFilters(params, tableState.filters)
            }

            if (currentCollectionId && currentCollectionId !== "all") {
                params.collection_id = Number(currentCollectionId)
            }

            const download = await reviewsApi.exportCsv(params)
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
            message.warning("Please select at least one review to view")
            return
        }
        if (!currentProjectId) {
            message.warning("Please select a project first")
            return
        }
        const projectId = Number(currentProjectId)
        const openedAnnotationIds = new Set<number>()
        let openedCount = 0
        let skippedCount = 0

        const source = selectedRecords ?? rows
        for (const key of selectedRowKeys) {
            const row = source.find((r) => r.id === key)
            const annotationId = row?.annotation_id != null ? Number(row.annotation_id) : NaN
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
            if (openedAnnotationIds.has(annotationId)) {
                continue
            }
            openedAnnotationIds.add(annotationId)
            openAnnotationViewTab(projectId, mediaId, annotationId)
            openedCount += 1
        }

        if (openedCount === 0) {
            message.warning("No viewable review selected")
        } else if (skippedCount > 0) {
            message.warning(`Skipped ${skippedCount} review(s) without associated media`)
        }
    }, [canReadMedia, currentProjectId, rows])

    return (
        <>
            <DataPageLayout
                title="Reviews"
                importConfig={{
                    endpoint: "/v1/reviews/imports",
                    resourceKey: "reviews",
                    importOnly: true,
                    fields: { project_id: currentProjectId, collection_id: currentCollectionId },
                    disabled: !canImportReviews || !currentProjectId || !currentCollectionId || currentCollectionId === "all",
                    disabledReason: canImportReviews
                        ? "Select a project and collection before importing reviews"
                        : "You do not have permission to import reviews",
                }}
                icon={ClipboardCheck}
                columns={COLUMNS}
                rows={rows}
                formFields={FORM_FIELDS}
                loading={loading}
                serverSide={true}
                totalRows={totalRows}
                rowKey="id"
                onTableStateChange={handleTableChange}
                loadAllMatchingRows={loadAllMatchingRows}
                selectionResetKey={selectionResetKey}
                defaultSortKey="annotation_id"
                defaultSortDir="asc"
                allowMultiEdit={true}
                onEditCustom={handleEdit}
                onDeleteCustom={handleDelete}
                onExportCustom={handleExport}
                onViewCustom={handleView}
                viewRequiresSingle={false}
                hideView={!canReadMedia}
                hideAdd={true}
                canEditRecord={(record) => rowCan(record, "edit")}
                canDeleteRecord={(record) => rowCan(record, "delete")}
            />
            <ReviewFormDrawer
                open={editDrawerOpen}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                canReassign={rowCan(editData, "reassign")}
                onClose={() => setEditDrawerOpen(false)}
                mode="edit"
                fields={FORM_FIELDS}
                initialData={editData}
                onSubmit={handleSubmit}
                submitting={submitting}
            />
            <BatchEditReviewDrawer
                open={batchEditRecords.length > 0}
                projectId={currentProjectId ? Number(currentProjectId) : null}
                records={batchEditRecords}
                onClose={() => setBatchEditRecords([])}
                onSuccess={() => {
                    setSelectionResetKey((key) => key + 1)
                    if (tableState) handleTableChange(tableState)
                }}
            />
        </>
    )
}
