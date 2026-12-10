import { useEffect, useMemo, useState } from "react"
import { Input, InputNumber, LoadingState, Select, message } from "@/components/ui"
import { annotationsApi } from "../../../../api/endpoints/annotations"
import { taxonsApi, type SoundClassificationPublic } from "../../../../api/endpoints/taxons"
import { isSelectScrollNearBottom } from "@/hooks/usePagedSelectOptions"
import { useTaxonSearchOptions } from "@/hooks/useTaxonSearchOptions"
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

export interface BatchEditAnnotationRecord {
    annotation_id: number
    media_type?: string | null
    taxon_id?: number | null
    taxon_scientific_name?: string | null
    taxon_common_name?: string | null
    taxon_name?: string | null
    sound_id?: number | null
    animal_sound_type?: string | null
    sound_distance_m?: number | null
    distance_not_estimable?: boolean | string | null
    object_type?: "organism" | "other" | string | null
    uncertain?: boolean | string | null
    individual_num?: number | null
    reference?: boolean | string | null
    comments?: string | null
}

type AnnotationBatchValues = {
    taxon_id: number | null
    sound_id: number | null
    animal_sound_type: string | null
    sound_distance_m: number | null
    distance_not_estimable: boolean | null
    object_type: "organism" | "other" | null
    uncertain: boolean | null
    individual_num: number | null
    reference: boolean | null
    comments: string | null
}

export interface BatchEditAnnotationDrawerProps {
    open: boolean
    projectId: number | null
    annotationIds: number[]
    records: BatchEditAnnotationRecord[]
    onClose: () => void
    onSuccess?: () => void
}

const OBJECT_TYPE_OPTIONS = [
    { label: "Organism", value: "organism" },
    { label: "Other", value: "other" },
]

export function BatchEditAnnotationDrawer({
    open,
    projectId,
    annotationIds,
    records,
    onClose,
    onSuccess,
}: BatchEditAnnotationDrawerProps) {
    const [saving, setSaving] = useState(false)
    const [soundClassifications, setSoundClassifications] = useState<SoundClassificationPublic[]>([])
    const [animalSoundTypes, setAnimalSoundTypes] = useState<Array<{ name?: string | null }>>([])
    const taxonSearch = useTaxonSearchOptions()

    const mediaKind = useMemo<"audio" | "photo" | "mixed">(() => {
        const types = new Set(
            records
                .map((r) => String(r.media_type ?? "").trim().toLowerCase())
                .filter(Boolean),
        )
        if (types.size === 1) {
            if (types.has("photo")) return "photo"
            if (types.has("audio")) return "audio"
        }
        return types.size > 1 ? "mixed" : "audio"
    }, [records])

    const summaries = useMemo(() => ({
        taxon_id: summarizeBatchField(records, (r) => r.taxon_id ?? null),
        sound_id: summarizeBatchField(records, (r) => r.sound_id ?? null),
        animal_sound_type: summarizeBatchField(records, (r) => r.animal_sound_type ?? null),
        sound_distance_m: summarizeBatchField(records, (r) => r.sound_distance_m ?? null),
        distance_not_estimable: summarizeBatchField(records, (r) => parseBatchBoolean(r.distance_not_estimable)),
        object_type: summarizeBatchField(records, (r) => {
            const raw = String(r.object_type ?? "").trim().toLowerCase()
            return raw === "organism" || raw === "other" ? raw : null
        }),
        uncertain: summarizeBatchField(records, (r) => parseBatchBoolean(r.uncertain)),
        individual_num: summarizeBatchField(records, (r) => r.individual_num ?? null),
        reference: summarizeBatchField(records, (r) => parseBatchBoolean(r.reference)),
        comments: summarizeBatchField(records, (r) => r.comments ?? null),
    }), [records])

    const { values, dirtyFields, setField, resetField } = useBatchEditState<AnnotationBatchValues>(
        open,
        summaries,
    )

    useEffect(() => {
        if (!open || mediaKind !== "audio") return
        taxonsApi.getSoundClassifications(true)
            .then((res) => setSoundClassifications(res || []))
            .catch(() => setSoundClassifications([]))
        taxonsApi.getAnimalSoundTypes(undefined, true)
            .then((res) => setAnimalSoundTypes(res || []))
            .catch(() => setAnimalSoundTypes([]))
    }, [open, mediaKind])

    useEffect(() => {
        if (!open) return
        const initialTaxonId = summaries.taxon_id.kind === "same" ? summaries.taxon_id.value : null
        if (initialTaxonId != null && records[0]) {
            const first = records[0]
            const common = first.taxon_common_name?.trim() || ""
            const sci = first.taxon_scientific_name?.trim() || ""
            const label =
                common && sci
                    ? `${common} - ${sci}`
                    : sci || common || first.taxon_name?.trim() || `Taxon ${initialTaxonId}`
            taxonSearch.reset({
                value: initialTaxonId,
                label,
                taxon: {
                    taxon_id: initialTaxonId,
                    cached_scientific_name: sci || null,
                    cached_common_name: common || null,
                },
            })
        } else {
            taxonSearch.reset(null)
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [open, summaries])

    const soundOptions = useMemo(
        () =>
            soundClassifications.map((sc) => ({
                value: sc.sound_id,
                label: `${sc.soundscape_component || "Other"} / ${sc.sound_type}`,
            })),
        [soundClassifications],
    )

    const animalSoundOptions = useMemo(() => {
        const seen = new Set<string>()
        const opts: Array<{ label: string; value: string }> = []
        for (const item of animalSoundTypes) {
            const name = String(item.name ?? "").trim()
            if (!name || seen.has(name)) continue
            seen.add(name)
            opts.push({ label: name, value: name })
        }
        return opts
    }, [animalSoundTypes])

    const handleSubmit = async () => {
        if (!projectId || annotationIds.length === 0 || dirtyFields.size === 0) return
        const updates = buildDirtyPayload(values, dirtyFields)
        if (updates.distance_not_estimable === true) {
            updates.sound_distance_m = null
        }
        setSaving(true)
        try {
            const res = await annotationsApi.batchUpdate(projectId, {
                annotation_ids: annotationIds,
                updates,
            })
            message.success(`Successfully updated ${res.updated_count} annotation(s)`)
            onSuccess?.()
            onClose()
        } catch (err: unknown) {
            message.error(err instanceof Error ? err.message : "Failed to batch update annotations")
        } finally {
            setSaving(false)
        }
    }

    return (
        <BatchEditDrawerShell
            open={open}
            title={`Batch Edit Annotations (${annotationIds.length})`}
            saving={saving}
            dirtyCount={dirtyFields.size}
            bannerVariant={mediaKind === "mixed" ? "warning" : "default"}
            banner={
                mediaKind === "mixed"
                    ? "Selection includes both audio and photo annotations. Audio-specific and photo-specific fields are hidden; only common fields can be applied across mixed types."
                    : `Only modified fields are sent. Untouched fields remain unchanged across all ${annotationIds.length} selected annotation(s).`
            }
            onClose={onClose}
            onSubmit={() => void handleSubmit()}
        >
            <div className="batch-edit-grid">
                {mediaKind === "photo" && (
                    <div className="batch-edit-field">
                        <BatchEditFieldHeader
                            label="Object Type"
                            required
                            isMixed={summaries.object_type.kind === "mixed"}
                            isDirty={dirtyFields.has("object_type")}
                            onReset={() => resetField("object_type")}
                        />
                        <Select
                            placeholder={summaries.object_type.kind === "mixed" && !dirtyFields.has("object_type") ? MIXED_VALUE_PLACEHOLDER : "Select object type"}
                            value={values.object_type ?? undefined}
                            onChange={(v) => setField("object_type", v as "organism" | "other")}
                            options={OBJECT_TYPE_OPTIONS}
                        />
                    </div>
                )}

                {mediaKind === "audio" && (
                    <div className="batch-edit-field">
                        <BatchEditFieldHeader
                            label="Sound Type"
                            required
                            isMixed={summaries.sound_id.kind === "mixed"}
                            isDirty={dirtyFields.has("sound_id")}
                            onReset={() => resetField("sound_id")}
                        />
                        <Select
                            showSearch
                            optionFilterProp="label"
                            placeholder={summaries.sound_id.kind === "mixed" && !dirtyFields.has("sound_id") ? MIXED_VALUE_PLACEHOLDER : "Select sound type"}
                            value={values.sound_id ?? undefined}
                            onChange={(v) => setField("sound_id", v)}
                            options={soundOptions}
                        />
                    </div>
                )}

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Taxon"
                        isMixed={summaries.taxon_id.kind === "mixed"}
                        isDirty={dirtyFields.has("taxon_id")}
                        onReset={() => resetField("taxon_id")}
                    />
                    <Select
                        allowClear
                        showSearch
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
                        label="Uncertain"
                        isMixed={summaries.uncertain.kind === "mixed"}
                        isDirty={dirtyFields.has("uncertain")}
                        onReset={() => resetField("uncertain")}
                    />
                    <Select
                        allowClear
                        placeholder={summaries.uncertain.kind === "mixed" && !dirtyFields.has("uncertain") ? MIXED_VALUE_PLACEHOLDER : "Select"}
                        value={boolToSelectValue(values.uncertain)}
                        onChange={(v) => setField("uncertain", v === undefined ? null : v === "true")}
                        options={BOOLEAN_SELECT_OPTIONS}
                    />
                </div>

                {mediaKind === "audio" && (
                    <>
                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Animal Sound"
                                isMixed={summaries.animal_sound_type.kind === "mixed"}
                                isDirty={dirtyFields.has("animal_sound_type")}
                                onReset={() => resetField("animal_sound_type")}
                            />
                            <Select
                                allowClear
                                showSearch
                                optionFilterProp="label"
                                placeholder={summaries.animal_sound_type.kind === "mixed" && !dirtyFields.has("animal_sound_type") ? MIXED_VALUE_PLACEHOLDER : "Select animal sound"}
                                value={values.animal_sound_type ?? undefined}
                                onChange={(v) => setField("animal_sound_type", v ?? null)}
                                options={animalSoundOptions}
                            />
                        </div>

                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Distance (m)"
                                isMixed={summaries.sound_distance_m.kind === "mixed"}
                                isDirty={dirtyFields.has("sound_distance_m")}
                                onReset={() => resetField("sound_distance_m")}
                            />
                            <InputNumber
                                style={{ width: "100%" }}
                                min={0}
                                precision={0}
                                disabled={values.distance_not_estimable === true}
                                placeholder={summaries.sound_distance_m.kind === "mixed" && !dirtyFields.has("sound_distance_m") ? MIXED_VALUE_PLACEHOLDER : "Meters"}
                                value={values.sound_distance_m}
                                onChange={(v) => setField("sound_distance_m", v == null ? null : Number(v))}
                            />
                        </div>

                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Not Estimable"
                                isMixed={summaries.distance_not_estimable.kind === "mixed"}
                                isDirty={dirtyFields.has("distance_not_estimable")}
                                onReset={() => resetField("distance_not_estimable")}
                            />
                            <Select
                                allowClear
                                placeholder={summaries.distance_not_estimable.kind === "mixed" && !dirtyFields.has("distance_not_estimable") ? MIXED_VALUE_PLACEHOLDER : "Select"}
                                value={boolToSelectValue(values.distance_not_estimable)}
                                onChange={(v) => {
                                    const nextVal = v === undefined ? null : v === "true"
                                    setField("distance_not_estimable", nextVal)
                                    if (nextVal === true) {
                                        setField("sound_distance_m", null)
                                    }
                                }}
                                options={BOOLEAN_SELECT_OPTIONS}
                            />
                        </div>
                    </>
                )}

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Indiv. Num"
                        isMixed={summaries.individual_num.kind === "mixed"}
                        isDirty={dirtyFields.has("individual_num")}
                        onReset={() => resetField("individual_num")}
                    />
                    <InputNumber
                        style={{ width: "100%" }}
                        min={1}
                        precision={0}
                        placeholder={summaries.individual_num.kind === "mixed" && !dirtyFields.has("individual_num") ? MIXED_VALUE_PLACEHOLDER : ">= 1"}
                        value={values.individual_num}
                        onChange={(v) => setField("individual_num", v == null ? null : Number(v))}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Reference"
                        required
                        isMixed={summaries.reference.kind === "mixed"}
                        isDirty={dirtyFields.has("reference")}
                        onReset={() => resetField("reference")}
                    />
                    <Select
                        placeholder={summaries.reference.kind === "mixed" && !dirtyFields.has("reference") ? MIXED_VALUE_PLACEHOLDER : "Select"}
                        value={boolToSelectValue(values.reference)}
                        onChange={(v) => setField("reference", v === "true")}
                        options={BOOLEAN_SELECT_OPTIONS}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Comments"
                        isMixed={summaries.comments.kind === "mixed"}
                        isDirty={dirtyFields.has("comments")}
                        onReset={() => resetField("comments")}
                    />
                    <Input.TextArea
                        rows={3}
                        placeholder={summaries.comments.kind === "mixed" && !dirtyFields.has("comments") ? MIXED_VALUE_PLACEHOLDER : "Optional comments"}
                        value={values.comments ?? ""}
                        onChange={(e) => setField("comments", e.target.value === "" ? null : e.target.value)}
                    />
                </div>
            </div>
        </BatchEditDrawerShell>
    )
}
