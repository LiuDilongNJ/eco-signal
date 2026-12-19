import { useEffect, useMemo, useState } from "react"
import { Input, LoadingState, Select, message } from "@/components/ui"
import { reviewsApi } from "../../../../api/endpoints/reviews"
import { isSelectScrollNearBottom } from "@/hooks/usePagedSelectOptions"
import { useTaxonSearchOptions } from "@/hooks/useTaxonSearchOptions"
import { ReviewerSelect } from "./ReviewerSelect"
import { BatchEditDrawerShell } from "./BatchEditDrawerShell"
import { BatchEditFieldHeader } from "./BatchEditFieldHeader"
import {
    MIXED_VALUE_PLACEHOLDER,
    buildDirtyPayload,
    summarizeBatchField,
    useBatchEditState,
} from "./batchEditUtils"

export interface BatchEditReviewRecord {
    annotation_id: number
    reviewer_id: number
    reviewer_name?: string
    capabilities?: { reassign?: boolean }
    annotation_review_status_id: number
    status_name?: string | null
    taxon_id?: number | null
    taxon_name?: string | null
    note?: string | null
}

type ReviewBatchValues = {
    reviewer_id: number | null
    annotation_review_status_id: number | null
    taxon_id: number | null
    note: string | null
}

export interface BatchEditReviewDrawerProps {
    open: boolean
    projectId: number | null
    records: BatchEditReviewRecord[]
    onClose: () => void
    onSuccess?: () => void
}

const REVIEW_STATUS_OPTIONS = [
    { label: "Accepted", value: 1 },
    { label: "Corrected", value: 2 },
    { label: "Rejected", value: 3 },
    { label: "Uncertain", value: 4 },
]

export function BatchEditReviewDrawer({
    open,
    projectId,
    records,
    onClose,
    onSuccess,
}: BatchEditReviewDrawerProps) {
    const [saving, setSaving] = useState(false)
    const taxonSearch = useTaxonSearchOptions()

    const summaries = useMemo(() => ({
        reviewer_id: summarizeBatchField(records, (r) => r.reviewer_id),
        annotation_review_status_id: summarizeBatchField(records, (r) => r.annotation_review_status_id),
        taxon_id: summarizeBatchField(records, (r) => r.taxon_id ?? null),
        note: summarizeBatchField(records, (r) => r.note ?? null),
    }), [records])

    const { values, dirtyFields, setField, resetField } = useBatchEditState<ReviewBatchValues>(
        open,
        summaries,
    )

    useEffect(() => {
        if (!open) return
        const initialTaxonId = summaries.taxon_id.kind === "same" ? summaries.taxon_id.value : null
        if (initialTaxonId != null && records[0]) {
            taxonSearch.reset({
                value: initialTaxonId,
                label: records[0].taxon_name?.trim() || `Taxon ${initialTaxonId}`,
                taxon: { taxon_id: initialTaxonId },
            })
        } else {
            taxonSearch.reset(null)
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [open, summaries])

    const canReassign = records.length > 0 && records.every((record) => record.capabilities?.reassign)
    const mixedReviewers = summaries.reviewer_id.kind === "mixed"

    const allCurrentlyCorrected = useMemo(
        () =>
            records.length > 0 &&
            records.every(
                (r) =>
                    r.annotation_review_status_id === 2 ||
                    String(r.status_name ?? "").toLowerCase().includes("correct"),
            ),
        [records],
    )

    const taxonEnabled = dirtyFields.has("annotation_review_status_id")
        ? values.annotation_review_status_id === 2
        : allCurrentlyCorrected

    const handleSubmit = async () => {
        if (!projectId || records.length === 0 || dirtyFields.size === 0) return
        const updates = buildDirtyPayload(values, dirtyFields)
        if ("annotation_review_status_id" in updates && updates.annotation_review_status_id == null) {
            message.error("Please select a valid review status")
            return
        }
        setSaving(true)
        try {
            const res = await reviewsApi.batchUpdate(projectId, {
                items: records.map((r) => ({
                    annotation_id: r.annotation_id,
                    reviewer_id: r.reviewer_id,
                })),
                updates,
            })
            message.success(`Successfully updated ${res.updated_count} review(s)`)
            onSuccess?.()
            onClose()
        } catch (err: unknown) {
            message.error(err instanceof Error ? err.message : "Failed to batch update reviews")
        } finally {
            setSaving(false)
        }
    }

    return (
        <BatchEditDrawerShell
            open={open}
            title={`Batch Edit Reviews (${records.length})`}
            saving={saving}
            dirtyCount={dirtyFields.size}
            banner="Updating review status marks matching annotation tasks as reviewed. Changing to a non-Corrected status clears taxon automatically."
            onClose={onClose}
            onSubmit={() => void handleSubmit()}
        >
            <div className="batch-edit-grid">
            <div className="batch-edit-field">
                <BatchEditFieldHeader
                    label="Status"
                    required
                    isMixed={summaries.annotation_review_status_id.kind === "mixed"}
                    isDirty={dirtyFields.has("annotation_review_status_id")}
                    onReset={() => resetField("annotation_review_status_id")}
                />
                <Select
                    placeholder={
                        summaries.annotation_review_status_id.kind === "mixed" && !dirtyFields.has("annotation_review_status_id")
                            ? MIXED_VALUE_PLACEHOLDER
                            : "Select status"
                    }
                    value={values.annotation_review_status_id ?? undefined}
                    onChange={(v: number) => {
                        setField("annotation_review_status_id", v)
                        if (v !== 2) {
                            setField("taxon_id", null)
                        }
                    }}
                    options={REVIEW_STATUS_OPTIONS}
                />
            </div>

            <div className="batch-edit-field">
                <BatchEditFieldHeader
                    label="Taxon"
                    helpText="Only applies when Status is Corrected"
                    isMixed={summaries.taxon_id.kind === "mixed"}
                    isDirty={dirtyFields.has("taxon_id")}
                    onReset={() => resetField("taxon_id")}
                />
                <Select
                    allowClear
                    showSearch
                    disabled={!taxonEnabled}
                    filterOption={false}
                    loading={taxonSearch.loading}
                    options={taxonSearch.options}
                    onSearch={taxonSearch.search}
                    onPopupScroll={(event) => {
                        if (isSelectScrollNearBottom(event.currentTarget)) {
                            taxonSearch.loadNext()
                        }
                    }}
                    notFoundContent={taxonSearch.query ? undefined : "Type a taxon name to search"}
                    popupRender={(menu) => (
                        <>
                            {menu}
                            {taxonSearch.loading ? (
                                <div className="batch-edit-dropdown-loading">
                                    <LoadingState size="sm" showLabel={false} />
                                </div>
                            ) : null}
                        </>
                    )}
                    placeholder={summaries.taxon_id.kind === "mixed" && !dirtyFields.has("taxon_id") ? MIXED_VALUE_PLACEHOLDER : "Search taxon"}
                    value={values.taxon_id ?? undefined}
                    onChange={(v: number | undefined) => {
                        taxonSearch.setCurrentOption(
                            v == null
                                ? null
                                : taxonSearch.options.find((opt) => opt.value === v) ?? null,
                        )
                        setField("taxon_id", v ?? null)
                    }}
                />
            </div>

            <div className="batch-edit-field">
                <BatchEditFieldHeader
                    label="Reviewer"
                    isMixed={mixedReviewers}
                    isDirty={dirtyFields.has("reviewer_id")}
                    onReset={() => resetField("reviewer_id")}
                />
                {canReassign ? (
                    <ReviewerSelect
                        open={open}
                        projectId={projectId}
                        annotationIds={records.map((record) => record.annotation_id)}
                        currentId={mixedReviewers ? null : records[0]?.reviewer_id}
                        currentName={records[0]?.reviewer_name}
                        placeholder={mixedReviewers ? MIXED_VALUE_PLACEHOLDER : undefined}
                        value={values.reviewer_id}
                        onChange={(value) => setField("reviewer_id", value)}
                    />
                ) : (
                    <Input readOnly value={mixedReviewers ? MIXED_VALUE_PLACEHOLDER : records[0]?.reviewer_name ?? ""} />
                )}
            </div>

            <div className="batch-edit-field">
                <BatchEditFieldHeader
                    label="Note"
                    helpText="Max 200 characters"
                    isMixed={summaries.note.kind === "mixed"}
                    isDirty={dirtyFields.has("note")}
                    onReset={() => resetField("note")}
                />
                <Input.TextArea
                    rows={3}
                    maxLength={200}
                    placeholder={summaries.note.kind === "mixed" && !dirtyFields.has("note") ? MIXED_VALUE_PLACEHOLDER : "Optional note"}
                    value={values.note ?? ""}
                    onChange={(e) => setField("note", e.target.value === "" ? null : e.target.value)}
                />
            </div>
            </div>
        </BatchEditDrawerShell>
    )
}
