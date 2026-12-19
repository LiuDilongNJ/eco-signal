import { useEffect, useMemo, useState } from "react"
import { Input, Select, message } from "@/components/ui"
import { collectionsApi } from "../../../../api/endpoints/collections"
import { validateOptionalHttpUrl } from "../../utils/urlValidation"
import { CollectionCreatorSelect } from "./CreatorSelect"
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

export interface BatchEditCollectionRecord {
    collection_id: number
    creator_id: number
    creator_name?: string | null
    sphere?: string | null
    doi?: string | null
    project_url?: string | null
    external_media_url?: string | null
    public_access?: boolean | string
    public_tags?: boolean | string
    description?: string | null
}

type CollectionBatchValues = {
    creator_id: number | null
    sphere: string | null
    doi: string | null
    project_url: string | null
    external_media_url: string | null
    public_access: boolean | null
    public_tags: boolean | null
    description: string | null
}

export interface BatchEditCollectionDrawerProps {
    open: boolean
    projectId?: number
    collectionIds: number[]
    records: BatchEditCollectionRecord[]
    onClose: () => void
    onSuccess?: () => void
}

export function BatchEditCollectionDrawer({
    open,
    projectId,
    collectionIds,
    records,
    onClose,
    onSuccess,
}: BatchEditCollectionDrawerProps) {
    const [saving, setSaving] = useState(false)
    const [spheres, setSpheres] = useState<Array<{ label: string; value: string }>>([])

    const summaries = useMemo(() => ({
        creator_id: summarizeBatchField(records, (r) => r.creator_id),
        sphere: summarizeBatchField(records, (r) => r.sphere ?? null),
        doi: summarizeBatchField(records, (r) => r.doi ?? null),
        project_url: summarizeBatchField(records, (r) => r.project_url ?? null),
        external_media_url: summarizeBatchField(records, (r) => r.external_media_url ?? null),
        public_access: summarizeBatchField(records, (r) => parseBatchBoolean(r.public_access)),
        public_tags: summarizeBatchField(records, (r) => parseBatchBoolean(r.public_tags)),
        description: summarizeBatchField(records, (r) => r.description ?? null),
    }), [records])

    const { values, dirtyFields, setField, resetField } = useBatchEditState<CollectionBatchValues>(
        open,
        summaries,
    )

    useEffect(() => {
        if (!open) return
        collectionsApi.getSpheres()
            .then((res) => {
                const raw = Array.isArray(res.data) ? res.data : []
                setSpheres(
                    raw.map((item: unknown) =>
                        typeof item === "string"
                            ? { label: item, value: item }
                            : {
                                label: String(
                                    (item as { label?: string; name?: string }).label ??
                                        (item as { name?: string }).name ??
                                        "",
                                ),
                                value: String(
                                    (item as { value?: string; id?: string; name?: string }).value ??
                                        (item as { id?: string }).id ??
                                        (item as { name?: string }).name ??
                                        "",
                                ),
                            },
                    ),
                )
            })
            .catch(() => setSpheres([]))
    }, [open])

    const projectUrlError = useMemo(
        () => (dirtyFields.has("project_url") ? validateOptionalHttpUrl(values.project_url, "External project URL") : null),
        [dirtyFields, values.project_url],
    )
    const externalMediaUrlError = useMemo(
        () =>
            dirtyFields.has("external_media_url")
                ? validateOptionalHttpUrl(values.external_media_url, "External Media URL")
                : null,
        [dirtyFields, values.external_media_url],
    )
    const hasValidationErrors = Boolean(projectUrlError || externalMediaUrlError)

    const handleSubmit = async () => {
        if (collectionIds.length === 0 || dirtyFields.size === 0 || hasValidationErrors) return
        const updates = buildDirtyPayload(values, dirtyFields)
        setSaving(true)
        try {
            const res = await collectionsApi.batchUpdate({
                collection_ids: collectionIds,
                updates,
            }, projectId)
            message.success(`Successfully updated ${res.updated_count} collection(s)`)
            onSuccess?.()
            onClose()
        } catch (err: unknown) {
            message.error(err instanceof Error ? err.message : "Failed to batch update collections")
        } finally {
            setSaving(false)
        }
    }

    return (
        <BatchEditDrawerShell
            open={open}
            title={`Batch Edit Collections (${collectionIds.length})`}
            saving={saving}
            dirtyCount={dirtyFields.size}
            disableApply={hasValidationErrors}
            banner="Only modified fields are sent. Public access requires every linked parent project to be public."
            onClose={onClose}
            onSubmit={() => void handleSubmit()}
        >
            <div className="batch-edit-grid">
                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Creator"
                        required
                        isMixed={summaries.creator_id.kind === "mixed"}
                        isDirty={dirtyFields.has("creator_id")}
                        onReset={() => resetField("creator_id")}
                    />
                    <CollectionCreatorSelect
                        open={open}
                        collectionIds={collectionIds}
                        projectId={projectId}
                        currentId={summaries.creator_id.kind === "same" ? summaries.creator_id.value : null}
                        currentName={records[0]?.creator_name}
                        placeholder={summaries.creator_id.kind === "mixed" ? MIXED_VALUE_PLACEHOLDER : undefined}
                        value={values.creator_id}
                        onChange={(value) => setField("creator_id", value)}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Sphere"
                        isMixed={summaries.sphere.kind === "mixed"}
                        isDirty={dirtyFields.has("sphere")}
                        onReset={() => resetField("sphere")}
                    />
                    <Select
                        allowClear
                        placeholder={summaries.sphere.kind === "mixed" && !dirtyFields.has("sphere") ? MIXED_VALUE_PLACEHOLDER : "Select sphere"}
                        value={values.sphere ?? undefined}
                        onChange={(v) => setField("sphere", v ?? null)}
                        options={spheres}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="External project URL"
                        helpText="link to an external project website for further contextual info"
                        isMixed={summaries.project_url.kind === "mixed"}
                        isDirty={dirtyFields.has("project_url")}
                        onReset={() => resetField("project_url")}
                    />
                    <Input
                        allowClear
                        status={projectUrlError ? "error" : undefined}
                        placeholder={summaries.project_url.kind === "mixed" && !dirtyFields.has("project_url") ? MIXED_VALUE_PLACEHOLDER : "https://..."}
                        value={values.project_url ?? ""}
                        onChange={(e) => setField("project_url", e.target.value === "" ? null : e.target.value)}
                    />
                    {projectUrlError ? <div className="batch-edit-error-text">{projectUrlError}</div> : null}
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="External Media URL"
                        helpText="link to an external data repository where recordings of this collection are also stored"
                        isMixed={summaries.external_media_url.kind === "mixed"}
                        isDirty={dirtyFields.has("external_media_url")}
                        onReset={() => resetField("external_media_url")}
                    />
                    <Input
                        allowClear
                        status={externalMediaUrlError ? "error" : undefined}
                        placeholder={summaries.external_media_url.kind === "mixed" && !dirtyFields.has("external_media_url") ? MIXED_VALUE_PLACEHOLDER : "https://..."}
                        value={values.external_media_url ?? ""}
                        onChange={(e) => setField("external_media_url", e.target.value === "" ? null : e.target.value)}
                    />
                    {externalMediaUrlError ? (
                        <div className="batch-edit-error-text">{externalMediaUrlError}</div>
                    ) : null}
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

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Public Access"
                        required
                        isMixed={summaries.public_access.kind === "mixed"}
                        isDirty={dirtyFields.has("public_access")}
                        onReset={() => resetField("public_access")}
                    />
                    <Select
                        placeholder={summaries.public_access.kind === "mixed" && !dirtyFields.has("public_access") ? MIXED_VALUE_PLACEHOLDER : "Select"}
                        value={boolToSelectValue(values.public_access)}
                        onChange={(v) => setField("public_access", v === "true")}
                        options={BOOLEAN_SELECT_OPTIONS}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Public Annotations"
                        required
                        isMixed={summaries.public_tags.kind === "mixed"}
                        isDirty={dirtyFields.has("public_tags")}
                        onReset={() => resetField("public_tags")}
                    />
                    <Select
                        placeholder={summaries.public_tags.kind === "mixed" && !dirtyFields.has("public_tags") ? MIXED_VALUE_PLACEHOLDER : "Select"}
                        value={boolToSelectValue(values.public_tags)}
                        onChange={(v) => setField("public_tags", v === "true")}
                        options={BOOLEAN_SELECT_OPTIONS}
                    />
                </div>
            </div>
        </BatchEditDrawerShell>
    )
}
