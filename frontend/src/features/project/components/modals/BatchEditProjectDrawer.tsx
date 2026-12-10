import { useMemo, useState } from "react"
import { Input, Select, message } from "@/components/ui"
import { projectsApi } from "../../../../api/endpoints/projects"
import { validateOptionalHttpUrl } from "../../utils/urlValidation"
import { BatchEditDrawerShell } from "./BatchEditDrawerShell"
import { BatchEditFieldHeader } from "./BatchEditFieldHeader"
import {
    BOOLEAN_SELECT_OPTIONS,
    MIXED_VALUE_PLACEHOLDER,
    boolToSelectValue,
    buildDirtyPayload,
    parseBatchBoolean,
    summarizeBatchField,
    useBatchEditState,
} from "./batchEditUtils"

export interface BatchEditProjectRecord {
    project_id: number
    url?: string | null
    doi?: string | null
    public?: boolean | string
    active?: boolean | string
    description?: string | null
}

type ProjectBatchValues = {
    url: string | null
    doi: string | null
    public: boolean | null
    active: boolean | null
    description: string | null
}

export interface BatchEditProjectDrawerProps {
    open: boolean
    projectIds: number[]
    records: BatchEditProjectRecord[]
    onClose: () => void
    onSuccess?: () => void
}

export function BatchEditProjectDrawer({
    open,
    projectIds,
    records,
    onClose,
    onSuccess,
}: BatchEditProjectDrawerProps) {
    const [saving, setSaving] = useState(false)

    const summaries = useMemo(() => ({
        url: summarizeBatchField(records, (r) => r.url ?? null),
        doi: summarizeBatchField(records, (r) => r.doi ?? null),
        public: summarizeBatchField(records, (r) => parseBatchBoolean(r.public)),
        active: summarizeBatchField(records, (r) => parseBatchBoolean(r.active)),
        description: summarizeBatchField(records, (r) => r.description ?? null),
    }), [records])

    const { values, dirtyFields, setField, resetField } = useBatchEditState<ProjectBatchValues>(
        open,
        summaries,
    )

    const urlError = useMemo(
        () => (dirtyFields.has("url") ? validateOptionalHttpUrl(values.url, "External project URL") : null),
        [dirtyFields, values.url],
    )

    const handleSubmit = async () => {
        if (projectIds.length === 0 || dirtyFields.size === 0 || urlError) return
        const updates = buildDirtyPayload(values, dirtyFields)
        setSaving(true)
        try {
            const res = await projectsApi.batchUpdate({
                project_ids: projectIds,
                updates,
            })
            message.success(`Successfully updated ${res.updated_count} project(s)`)
            onSuccess?.()
            onClose()
        } catch (err: unknown) {
            message.error(err instanceof Error ? err.message : "Failed to batch update projects")
        } finally {
            setSaving(false)
        }
    }

    return (
        <BatchEditDrawerShell
            open={open}
            title={`Batch Edit Projects (${projectIds.length})`}
            saving={saving}
            dirtyCount={dirtyFields.size}
            disableApply={Boolean(urlError)}
            banner="Only modified fields are sent. Making a project private is blocked if any linked collection allows public access."
            onClose={onClose}
            onSubmit={() => void handleSubmit()}
        >
            <div className="batch-edit-grid">
                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="External project URL"
                        helpText="link to an external project website for further contextual info"
                        isMixed={summaries.url.kind === "mixed"}
                        isDirty={dirtyFields.has("url")}
                        onReset={() => resetField("url")}
                    />
                    <Input
                        allowClear
                        status={urlError ? "error" : undefined}
                        placeholder={summaries.url.kind === "mixed" && !dirtyFields.has("url") ? MIXED_VALUE_PLACEHOLDER : "https://..."}
                        value={values.url ?? ""}
                        onChange={(e) => setField("url", e.target.value === "" ? null : e.target.value)}
                    />
                    {urlError ? <div className="batch-edit-error-text">{urlError}</div> : null}
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="DOI"
                        isMixed={summaries.doi.kind === "mixed"}
                        isDirty={dirtyFields.has("doi")}
                        onReset={() => resetField("doi")}
                    />
                    <Input
                        allowClear
                        placeholder={summaries.doi.kind === "mixed" && !dirtyFields.has("doi") ? MIXED_VALUE_PLACEHOLDER : "Enter DOI"}
                        value={values.doi ?? ""}
                        onChange={(e) => setField("doi", e.target.value === "" ? null : e.target.value)}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Public"
                        required
                        isMixed={summaries.public.kind === "mixed"}
                        isDirty={dirtyFields.has("public")}
                        onReset={() => resetField("public")}
                    />
                    <Select
                        placeholder={summaries.public.kind === "mixed" && !dirtyFields.has("public") ? MIXED_VALUE_PLACEHOLDER : "Select"}
                        value={boolToSelectValue(values.public)}
                        onChange={(v) => setField("public", v === "true")}
                        options={BOOLEAN_SELECT_OPTIONS}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Active"
                        required
                        isMixed={summaries.active.kind === "mixed"}
                        isDirty={dirtyFields.has("active")}
                        onReset={() => resetField("active")}
                    />
                    <Select
                        placeholder={summaries.active.kind === "mixed" && !dirtyFields.has("active") ? MIXED_VALUE_PLACEHOLDER : "Select"}
                        value={boolToSelectValue(values.active)}
                        onChange={(v) => setField("active", v === "true")}
                        options={BOOLEAN_SELECT_OPTIONS}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Description"
                        isMixed={summaries.description.kind === "mixed"}
                        isDirty={dirtyFields.has("description")}
                        onReset={() => resetField("description")}
                    />
                    <Input.TextArea
                        rows={3}
                        placeholder={summaries.description.kind === "mixed" && !dirtyFields.has("description") ? MIXED_VALUE_PLACEHOLDER : "Optional description"}
                        value={values.description ?? ""}
                        onChange={(e) => setField("description", e.target.value === "" ? null : e.target.value)}
                    />
                </div>
            </div>
        </BatchEditDrawerShell>
    )
}
