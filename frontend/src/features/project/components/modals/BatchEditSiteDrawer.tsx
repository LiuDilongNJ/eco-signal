import { useEffect, useMemo, useState } from "react"
import { InputNumber, LoadingState, Select, message } from "@/components/ui"
import { useGadm } from "../hooks/useGadm"
import { useGeoOptions, type GeoOptionsFilter } from "../hooks/useGeoOptions"
import { sitesApi } from "../../../../api/endpoints/sites"
import { isSelectScrollNearBottom } from "@/hooks/usePagedSelectOptions"
import { BatchEditDrawerShell } from "./BatchEditDrawerShell"
import { BatchEditFieldHeader } from "./BatchEditFieldHeader"
import {
    MIXED_VALUE_PLACEHOLDER,
    buildDirtyPayload,
    summarizeBatchField,
    useBatchEditState,
} from "./batchEditUtils"

export interface BatchEditSiteRecord {
    site_id: number
    latitude?: number | null
    longitude?: number | null
    topography_m?: number | null
    freshwater_depth_m?: number | null
    realm_id?: number | null
    realm?: string | null
    realm_name?: string | null
    biome_id?: number | null
    biome?: string | null
    biome_name?: string | null
    functional_type_id?: number | null
    functional_type?: string | null
    functional_type_name?: string | null
    iho_id?: number | null
    iho?: string | null
    gadm0_gid?: string | null
    gadm0?: string | null
    gadm1_gid?: string | null
    gadm1?: string | null
    gadm2_gid?: string | null
    gadm2?: string | null
}

type SiteBatchValues = {
    topography_m: number | null
    freshwater_depth_m: number | null
    realm_id: number | null
    biome_id: number | null
    functional_type_id: number | null
    iho_id: number | null
    gadm0_gid: string | null
    gadm1_gid: string | null
    gadm2_gid: string | null
}

export interface BatchEditSiteDrawerProps {
    open: boolean
    projectId: number | null
    siteIds: number[]
    records: BatchEditSiteRecord[]
    onClose: () => void
    onSuccess?: () => void
}

function toGadmOptions(rows: Array<{ gid?: string; name: string; name_zh?: string }>) {
    return rows
        .filter((o) => o.gid != null && o.gid !== "")
        .map((o) => ({
            label: o.name_zh ? `${o.name} (${o.name_zh})` : o.name,
            value: String(o.gid),
        }))
}

export function BatchEditSiteDrawer({
    open,
    projectId,
    siteIds,
    records,
    onClose,
    onSuccess,
}: BatchEditSiteDrawerProps) {
    const [saving, setSaving] = useState(false)

    const summaries = useMemo(() => ({
        topography_m: summarizeBatchField(records, (r) => r.topography_m ?? null),
        freshwater_depth_m: summarizeBatchField(records, (r) => r.freshwater_depth_m ?? null),
        realm_id: summarizeBatchField(records, (r) => r.realm_id ?? null),
        biome_id: summarizeBatchField(records, (r) => r.biome_id ?? null),
        functional_type_id: summarizeBatchField(records, (r) => r.functional_type_id ?? null),
        iho_id: summarizeBatchField(records, (r) => r.iho_id ?? null),
        gadm0_gid: summarizeBatchField(records, (r) => r.gadm0_gid ?? null),
        gadm1_gid: summarizeBatchField(records, (r) => r.gadm1_gid ?? null),
        gadm2_gid: summarizeBatchField(records, (r) => r.gadm2_gid ?? null),
    }), [records])

    const { values, dirtyFields, setFields, resetField } = useBatchEditState<SiteBatchValues>(
        open,
        summaries,
    )

    const gadm0State = useGadm(0)
    const gadm1State = useGadm(1, values.gadm0_gid)
    const gadm2State = useGadm(2, values.gadm1_gid)
    const ihoState = useGeoOptions("iho")
    const realmState = useGeoOptions("realm")

    const biomeFilter = useMemo<GeoOptionsFilter>(
        () => ({ parentRealmId: values.realm_id }),
        [values.realm_id],
    )
    const functionalFilter = useMemo<GeoOptionsFilter>(
        () => ({ parentBiomeId: values.biome_id }),
        [values.biome_id],
    )
    const biomeState = useGeoOptions("biome", biomeFilter)
    const functionalState = useGeoOptions("functionalType", functionalFilter)

    useEffect(() => {
        if (!open || !records[0]) return
        const sample = records[0]
        if (summaries.realm_id.kind === "same" && summaries.realm_id.value != null) {
            realmState.setCurrentOption({
                id: summaries.realm_id.value,
                name: String(sample.realm_name || sample.realm || summaries.realm_id.value),
            })
        }
        if (summaries.biome_id.kind === "same" && summaries.biome_id.value != null) {
            biomeState.setCurrentOption({
                id: summaries.biome_id.value,
                name: String(sample.biome_name || sample.biome || summaries.biome_id.value),
            })
        }
        if (summaries.functional_type_id.kind === "same" && summaries.functional_type_id.value != null) {
            functionalState.setCurrentOption({
                id: summaries.functional_type_id.value,
                name: String(sample.functional_type_name || sample.functional_type || summaries.functional_type_id.value),
            })
        }
        if (summaries.iho_id.kind === "same" && summaries.iho_id.value != null) {
            ihoState.setCurrentOption({
                gid: String(summaries.iho_id.value),
                name: String(sample.iho || summaries.iho_id.value),
            })
        }
        if (summaries.gadm0_gid.kind === "same" && summaries.gadm0_gid.value) {
            gadm0State.setCurrentOption({
                gid: summaries.gadm0_gid.value,
                name: String(sample.gadm0 || summaries.gadm0_gid.value),
            })
        }
        if (summaries.gadm1_gid.kind === "same" && summaries.gadm1_gid.value) {
            gadm1State.setCurrentOption({
                gid: summaries.gadm1_gid.value,
                name: String(sample.gadm1 || summaries.gadm1_gid.value),
            })
        }
        if (summaries.gadm2_gid.kind === "same" && summaries.gadm2_gid.value) {
            gadm2State.setCurrentOption({
                gid: summaries.gadm2_gid.value,
                name: String(sample.gadm2 || summaries.gadm2_gid.value),
            })
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [open, summaries])

    const hasCoordinateSites = useMemo(
        () => records.some((r) => r.latitude != null || r.longitude != null),
        [records],
    )
    const hasIho = values.iho_id != null
    const hasGadm0 = Boolean(values.gadm0_gid)

    const handleSubmit = async () => {
        if (!projectId || siteIds.length === 0 || dirtyFields.size === 0) return
        const updates = buildDirtyPayload(values, dirtyFields)
        setSaving(true)
        try {
            const res = await sitesApi.batchUpdate({ site_ids: siteIds, updates }, projectId)
            message.success(`Successfully updated ${res.updated_count} site(s)`)
            onSuccess?.()
            onClose()
        } catch (err: unknown) {
            message.error(err instanceof Error ? err.message : "Failed to batch update sites")
        } finally {
            setSaving(false)
        }
    }

    return (
        <BatchEditDrawerShell
            open={open}
            title={`Batch Edit Sites (${siteIds.length})`}
            saving={saving}
            dirtyCount={dirtyFields.size}
            banner="Only modified fields are sent. GADM terrestrial regions and IHO marine regions are mutually exclusive."
            onClose={onClose}
            onSubmit={() => void handleSubmit()}
        >
            <div className="batch-edit-grid">
                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Topography (m)"
                        helpText="Negative or positive values for depth below sea level or altitude above sea level."
                        isMixed={summaries.topography_m.kind === "mixed"}
                        isDirty={dirtyFields.has("topography_m")}
                        onReset={() => resetField("topography_m")}
                    />
                    <InputNumber
                        style={{ width: "100%" }}
                        min={-10900}
                        max={8849}
                        placeholder={summaries.topography_m.kind === "mixed" && !dirtyFields.has("topography_m") ? MIXED_VALUE_PLACEHOLDER : "Meters"}
                        value={values.topography_m}
                        onChange={(v) => setFields({ topography_m: v == null ? null : Number(v) }, ["topography_m"])}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Water Depth (m)"
                        helpText="Depth of sampling site within freshwater body."
                        isMixed={summaries.freshwater_depth_m.kind === "mixed"}
                        isDirty={dirtyFields.has("freshwater_depth_m")}
                        onReset={() => resetField("freshwater_depth_m")}
                    />
                    <InputNumber
                        style={{ width: "100%" }}
                        min={0}
                        placeholder={summaries.freshwater_depth_m.kind === "mixed" && !dirtyFields.has("freshwater_depth_m") ? MIXED_VALUE_PLACEHOLDER : "Meters"}
                        value={values.freshwater_depth_m}
                        onChange={(v) => setFields({ freshwater_depth_m: v == null ? null : Number(v) }, ["freshwater_depth_m"])}
                    />
                </div>

                <div className="batch-edit-section-title">
                    Administrative Region (GADM or IHO)
                </div>

                {hasCoordinateSites ? (
                    <div className="batch-edit-banner batch-edit-banner--warning">
                        Administrative region fields are disabled because one or more selected sites use GPS coordinates.
                    </div>
                ) : null}

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="GADM0"
                        helpText="Terrestrial administrative region (GADM). Mutually exclusive with IHO sea area in broad administrative mode."
                        isMixed={summaries.gadm0_gid.kind === "mixed"}
                        isDirty={dirtyFields.has("gadm0_gid")}
                        onReset={() => resetField("gadm0_gid")}
                    />
                    <Select
                        allowClear
                        showSearch
                        filterOption={false}
                        disabled={hasCoordinateSites || hasIho}
                        loading={gadm0State.loading}
                        onSearch={gadm0State.search}
                        onPopupScroll={(e) => {
                            if (isSelectScrollNearBottom(e.currentTarget)) gadm0State.loadNext()
                        }}
                        options={toGadmOptions(gadm0State.options)}
                        placeholder={summaries.gadm0_gid.kind === "mixed" && !dirtyFields.has("gadm0_gid") ? MIXED_VALUE_PLACEHOLDER : "Select GADM0"}
                        value={values.gadm0_gid ?? undefined}
                        onChange={(v) =>
                            setFields(
                                { gadm0_gid: v ?? null, gadm1_gid: null, gadm2_gid: null },
                                ["gadm0_gid", "gadm1_gid", "gadm2_gid"],
                            )
                        }
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="GADM1"
                        isMixed={summaries.gadm1_gid.kind === "mixed"}
                        isDirty={dirtyFields.has("gadm1_gid")}
                        onReset={() => resetField("gadm1_gid")}
                    />
                    <Select
                        allowClear
                        showSearch
                        filterOption={false}
                        disabled={hasCoordinateSites || !hasGadm0 || hasIho}
                        loading={gadm1State.loading}
                        onSearch={gadm1State.search}
                        onPopupScroll={(e) => {
                            if (isSelectScrollNearBottom(e.currentTarget)) gadm1State.loadNext()
                        }}
                        options={toGadmOptions(gadm1State.options)}
                        placeholder={summaries.gadm1_gid.kind === "mixed" && !dirtyFields.has("gadm1_gid") ? MIXED_VALUE_PLACEHOLDER : "Select GADM1"}
                        value={values.gadm1_gid ?? undefined}
                        onChange={(v) =>
                            setFields(
                                { gadm1_gid: v ?? null, gadm2_gid: null },
                                ["gadm1_gid", "gadm2_gid"],
                            )
                        }
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="GADM2"
                        isMixed={summaries.gadm2_gid.kind === "mixed"}
                        isDirty={dirtyFields.has("gadm2_gid")}
                        onReset={() => resetField("gadm2_gid")}
                    />
                    <Select
                        allowClear
                        showSearch
                        filterOption={false}
                        disabled={hasCoordinateSites || !values.gadm1_gid || hasIho}
                        loading={gadm2State.loading}
                        onSearch={gadm2State.search}
                        onPopupScroll={(e) => {
                            if (isSelectScrollNearBottom(e.currentTarget)) gadm2State.loadNext()
                        }}
                        options={toGadmOptions(gadm2State.options)}
                        placeholder={summaries.gadm2_gid.kind === "mixed" && !dirtyFields.has("gadm2_gid") ? MIXED_VALUE_PLACEHOLDER : "Select GADM2"}
                        value={values.gadm2_gid ?? undefined}
                        onChange={(v) => setFields({ gadm2_gid: v ?? null }, ["gadm2_gid"])}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="IHO"
                        helpText="Marine sea area (IHO). Mutually exclusive with GADM in broad administrative mode."
                        isMixed={summaries.iho_id.kind === "mixed"}
                        isDirty={dirtyFields.has("iho_id")}
                        onReset={() => resetField("iho_id")}
                    />
                    <Select
                        allowClear
                        showSearch
                        filterOption={false}
                        disabled={hasCoordinateSites || hasGadm0}
                        loading={ihoState.loading}
                        onSearch={ihoState.search}
                        onPopupScroll={(e) => {
                            if (isSelectScrollNearBottom(e.currentTarget)) ihoState.loadNext()
                        }}
                        popupRender={(menu) => (
                            <>
                                {menu}
                                {ihoState.loading ? (
                                    <div className="batch-edit-dropdown-loading">
                                        <LoadingState size="sm" showLabel={false} />
                                    </div>
                                ) : null}
                            </>
                        )}
                        options={ihoState.options.map((i) => ({ label: i.name, value: Number(i.id ?? i.gid) }))}
                        placeholder={summaries.iho_id.kind === "mixed" && !dirtyFields.has("iho_id") ? MIXED_VALUE_PLACEHOLDER : "Select IHO"}
                        value={values.iho_id ?? undefined}
                        onChange={(v) => setFields({ iho_id: v ?? null }, ["iho_id"])}
                    />
                </div>

                <div className="batch-edit-section-title">
                    IUCN Ecosystem Classification
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Realm"
                        isMixed={summaries.realm_id.kind === "mixed"}
                        isDirty={dirtyFields.has("realm_id")}
                        onReset={() => resetField("realm_id")}
                    />
                    <Select
                        allowClear
                        showSearch
                        filterOption={false}
                        loading={realmState.loading}
                        onSearch={realmState.search}
                        onPopupScroll={(e) => {
                            if (isSelectScrollNearBottom(e.currentTarget)) realmState.loadNext()
                        }}
                        options={realmState.options.map((r) => ({ label: r.name, value: Number(r.id) }))}
                        placeholder={summaries.realm_id.kind === "mixed" && !dirtyFields.has("realm_id") ? MIXED_VALUE_PLACEHOLDER : "Select realm"}
                        value={values.realm_id ?? undefined}
                        onChange={(v) =>
                            setFields(
                                { realm_id: v ?? null, biome_id: null, functional_type_id: null },
                                ["realm_id", "biome_id", "functional_type_id"],
                            )
                        }
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Biome"
                        isMixed={summaries.biome_id.kind === "mixed"}
                        isDirty={dirtyFields.has("biome_id")}
                        onReset={() => resetField("biome_id")}
                    />
                    <Select
                        allowClear
                        showSearch
                        filterOption={false}
                        disabled={values.realm_id == null}
                        loading={biomeState.loading}
                        onSearch={biomeState.search}
                        onPopupScroll={(e) => {
                            if (isSelectScrollNearBottom(e.currentTarget)) biomeState.loadNext()
                        }}
                        options={biomeState.options.map((b) => ({ label: b.name, value: Number(b.id) }))}
                        placeholder={summaries.biome_id.kind === "mixed" && !dirtyFields.has("biome_id") ? MIXED_VALUE_PLACEHOLDER : "Select biome"}
                        value={values.biome_id ?? undefined}
                        onChange={(v) =>
                            setFields(
                                { biome_id: v ?? null, functional_type_id: null },
                                ["biome_id", "functional_type_id"],
                            )
                        }
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Functional Type"
                        isMixed={summaries.functional_type_id.kind === "mixed"}
                        isDirty={dirtyFields.has("functional_type_id")}
                        onReset={() => resetField("functional_type_id")}
                    />
                    <Select
                        allowClear
                        showSearch
                        filterOption={false}
                        disabled={values.biome_id == null}
                        loading={functionalState.loading}
                        onSearch={functionalState.search}
                        onPopupScroll={(e) => {
                            if (isSelectScrollNearBottom(e.currentTarget)) functionalState.loadNext()
                        }}
                        options={functionalState.options.map((f) => ({ label: f.name, value: Number(f.id) }))}
                        placeholder={summaries.functional_type_id.kind === "mixed" && !dirtyFields.has("functional_type_id") ? MIXED_VALUE_PLACEHOLDER : "Select functional type"}
                        value={values.functional_type_id ?? undefined}
                        onChange={(v) => setFields({ functional_type_id: v ?? null }, ["functional_type_id"])}
                    />
                </div>
            </div>
        </BatchEditDrawerShell>
    )
}
