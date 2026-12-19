import { useMemo, useState } from "react"
import { ExternalLink } from "lucide-react"
import { Input, InputNumber, Select, message } from "@/components/ui"
import { mediaApi, type MediaPublic } from "../../../../api/endpoints/media"
import type { SiteOption } from "../../../../api/endpoints/sites"
import type { LicenseOption } from "../../../../api/endpoints/licenses"
import type { SensorOption } from "../../../../api/endpoints/sensors"
import type { UserOption } from "../../../../api/endpoints/users"
import {
    filterSensorsForMediaType,
    formatSensorOptionLabel,
    GAIN_FIELD_HELP_TEXT,
    LICENSE_CHOOSER_URL,
} from "./mediaForm"
import { CreatorSelect } from "./CreatorSelect"
import { BatchEditDrawerShell } from "./BatchEditDrawerShell"
import { BatchEditFieldHeader } from "./BatchEditFieldHeader"
import {
    MIXED_VALUE_PLACEHOLDER,
    buildDirtyPayload,
    summarizeBatchField,
    useBatchEditState,
} from "./batchEditUtils"

export interface BatchEditMediaRecord {
    media_id?: number
    media_type?: string | null
    is_metadata?: boolean
    site_id?: number | null
    sensor_id?: number | null
    license_id?: number | null
    creator_id?: number | null
    creator_name?: string | null
    medium?: string | null
    doi?: string | null
    note?: string | null
    recording_gain_db?: number | null
    sampling_rate_hz?: number | null
    bit_depth?: number | null
    channel_num?: number | null
    duration_s?: number | null
    duty_cycle_recording?: number | null
    duty_cycle_period?: number | null
    audio_setting?: MediaPublic["audio_setting"]
}

type MediaBatchValues = {
    site_id: number | null
    sensor_id: number | null
    license_id: number | null
    creator_id: number | null
    medium: string | null
    doi: string | null
    note: string | null
    recording_gain_db: number | null
    duty_cycle_recording: number | null
    duty_cycle_period: number | null
    sampling_rate_hz: number | null
    bit_depth: number | null
    channel_num: number | null
    duration_s: number | null
}

export interface BatchEditMediaDrawerProps {
    open: boolean
    mediaType: "audio" | "photo"
    projectId: number | null
    mediaIds: number[]
    records: BatchEditMediaRecord[]
    siteOptions?: SiteOption[]
    licenseOptions?: LicenseOption[]
    sensorOptions?: SensorOption[]
    userOptions?: UserOption[]
    creatorsLoading?: boolean
    onClose: () => void
    onSuccess?: () => void
}

const MEDIUM_OPTIONS = [
    { label: "Air", value: "Air" },
    { label: "Water", value: "Water" },
]

function getAudioSettingNumber(
    record: BatchEditMediaRecord,
    key: "recording_gain_db" | "sampling_rate_hz" | "bit_depth" | "channel_num" | "duration_s",
): number | null {
    const raw = record.audio_setting?.[key] ?? record[key]
    if (raw === undefined || raw === null) return null
    const parsed = Number(raw)
    return Number.isFinite(parsed) ? parsed : null
}

export function BatchEditMediaDrawer({
    open,
    mediaType,
    projectId,
    mediaIds,
    records,
    siteOptions = [],
    licenseOptions = [],
    sensorOptions = [],
    userOptions = [],
    creatorsLoading,
    onClose,
    onSuccess,
}: BatchEditMediaDrawerProps) {
    const [saving, setSaving] = useState(false)

    const hasPhotoMedia = useMemo(
        () => mediaType === "photo" || records.some((r) => String(r.media_type ?? "").toLowerCase() === "photo"),
        [mediaType, records],
    )
    const allMetadata = useMemo(
        () => records.length > 0 && records.every((r) => Boolean(r.is_metadata)),
        [records],
    )

    const summaries = useMemo(() => ({
        site_id: summarizeBatchField(records, (r) => r.site_id ?? null),
        sensor_id: summarizeBatchField(records, (r) => r.sensor_id ?? null),
        license_id: summarizeBatchField(records, (r) => r.license_id ?? null),
        creator_id: summarizeBatchField(records, (r) => r.creator_id ?? null),
        medium: summarizeBatchField(records, (r) => r.medium ?? null),
        doi: summarizeBatchField(records, (r) => r.doi ?? null),
        note: summarizeBatchField(records, (r) => r.note ?? null),
        recording_gain_db: summarizeBatchField(records, (r) => getAudioSettingNumber(r, "recording_gain_db")),
        duty_cycle_recording: summarizeBatchField(records, (r) => r.duty_cycle_recording ?? null),
        duty_cycle_period: summarizeBatchField(records, (r) => r.duty_cycle_period ?? null),
        sampling_rate_hz: summarizeBatchField(records, (r) => getAudioSettingNumber(r, "sampling_rate_hz")),
        bit_depth: summarizeBatchField(records, (r) => getAudioSettingNumber(r, "bit_depth")),
        channel_num: summarizeBatchField(records, (r) => getAudioSettingNumber(r, "channel_num")),
        duration_s: summarizeBatchField(records, (r) => getAudioSettingNumber(r, "duration_s")),
    }), [records])

    const { values, dirtyFields, setField, resetField } = useBatchEditState<MediaBatchValues>(
        open,
        summaries,
    )

    const filteredSensors = useMemo(
        () => filterSensorsForMediaType(sensorOptions, hasPhotoMedia ? "photo" : "audio"),
        [hasPhotoMedia, sensorOptions],
    )

    const fieldErrors = useMemo(() => {
        const gain = dirtyFields.has("recording_gain_db") && values.recording_gain_db == null
            ? "Gain (dB) is required; click Reset to keep unchanged"
            : null
        const rate = dirtyFields.has("sampling_rate_hz") && values.sampling_rate_hz == null
            ? "Sample Rate (Hz) is required; click Reset to keep unchanged"
            : null
        const duration = dirtyFields.has("duration_s") && values.duration_s == null
            ? "Duration (s) is required; click Reset to keep unchanged"
            : null
        return { recording_gain_db: gain, sampling_rate_hz: rate, duration_s: duration }
    }, [dirtyFields, values.duration_s, values.recording_gain_db, values.sampling_rate_hz])

    const hasValidationErrors = Boolean(
        fieldErrors.recording_gain_db || fieldErrors.sampling_rate_hz || fieldErrors.duration_s,
    )

    const handleSubmit = async () => {
        if (!projectId || mediaIds.length === 0 || dirtyFields.size === 0 || hasValidationErrors) return
        const updates = buildDirtyPayload(values, dirtyFields)
        setSaving(true)
        try {
            const res = await mediaApi.batchUpdate(projectId, {
                media_ids: mediaIds,
                updates,
            })
            message.success(`Successfully updated ${res.updated_count} ${mediaType} record(s)`)
            onSuccess?.()
            onClose()
        } catch (err: unknown) {
            message.error(err instanceof Error ? err.message : "Failed to batch update media")
        } finally {
            setSaving(false)
        }
    }

    return (
        <BatchEditDrawerShell
            open={open}
            title={`Batch Edit ${mediaType === "photo" ? "Photos" : "Audio"} (${mediaIds.length})`}
            saving={saving}
            dirtyCount={dirtyFields.size}
            disableApply={hasValidationErrors}
            banner="Only modified fields are sent to the server. Untouched fields remain unchanged for every selected record."
            onClose={onClose}
            onSubmit={() => void handleSubmit()}
        >
            <div className="batch-edit-grid">
                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Site"
                        isMixed={summaries.site_id.kind === "mixed"}
                        isDirty={dirtyFields.has("site_id")}
                        onReset={() => resetField("site_id")}
                    />
                    <Select
                        allowClear
                        showSearch
                        optionFilterProp="label"
                        placeholder={summaries.site_id.kind === "mixed" && !dirtyFields.has("site_id") ? MIXED_VALUE_PLACEHOLDER : "Select site"}
                        value={values.site_id ?? undefined}
                        onChange={(v) => setField("site_id", v ?? null)}
                        options={siteOptions.map((s) => ({ label: s.name, value: s.site_id }))}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Sensor"
                        required
                        isMixed={summaries.sensor_id.kind === "mixed"}
                        isDirty={dirtyFields.has("sensor_id")}
                        onReset={() => resetField("sensor_id")}
                    />
                    <Select
                        showSearch
                        optionFilterProp="label"
                        placeholder={summaries.sensor_id.kind === "mixed" && !dirtyFields.has("sensor_id") ? MIXED_VALUE_PLACEHOLDER : "Select sensor"}
                        value={values.sensor_id ?? undefined}
                        onChange={(v) => setField("sensor_id", v)}
                        options={filteredSensors.map((s) => ({
                            label: formatSensorOptionLabel(s),
                            value: s.sensor_id,
                        }))}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Medium"
                        isMixed={summaries.medium.kind === "mixed"}
                        isDirty={dirtyFields.has("medium")}
                        onReset={() => resetField("medium")}
                    />
                    <Select
                        allowClear
                        placeholder={summaries.medium.kind === "mixed" && !dirtyFields.has("medium") ? MIXED_VALUE_PLACEHOLDER : "Select medium"}
                        value={values.medium ?? undefined}
                        onChange={(v) => setField("medium", v ?? null)}
                        options={MEDIUM_OPTIONS}
                    />
                </div>

                {!hasPhotoMedia && (
                    <div className="batch-edit-field">
                        <BatchEditFieldHeader
                            label="Gain (dB)"
                            required
                            helpText={GAIN_FIELD_HELP_TEXT}
                            isMixed={summaries.recording_gain_db.kind === "mixed"}
                            isDirty={dirtyFields.has("recording_gain_db")}
                            onReset={() => resetField("recording_gain_db")}
                        />
                        <InputNumber
                            style={{ width: "100%" }}
                            status={fieldErrors.recording_gain_db ? "error" : undefined}
                            placeholder={summaries.recording_gain_db.kind === "mixed" && !dirtyFields.has("recording_gain_db") ? MIXED_VALUE_PLACEHOLDER : "dB"}
                            value={values.recording_gain_db}
                            onChange={(v) => setField("recording_gain_db", v == null ? null : Number(v))}
                        />
                        {fieldErrors.recording_gain_db ? (
                            <div className="batch-edit-error-text">{fieldErrors.recording_gain_db}</div>
                        ) : null}
                    </div>
                )}

                {!hasPhotoMedia && allMetadata && (
                    <>
                        <div className="batch-edit-section-title">
                            Metadata Audio Parameters
                        </div>
                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Sample Rate (Hz)"
                                required
                                isMixed={summaries.sampling_rate_hz.kind === "mixed"}
                                isDirty={dirtyFields.has("sampling_rate_hz")}
                                onReset={() => resetField("sampling_rate_hz")}
                            />
                            <InputNumber
                                style={{ width: "100%" }}
                                min={1}
                                status={fieldErrors.sampling_rate_hz ? "error" : undefined}
                                placeholder={summaries.sampling_rate_hz.kind === "mixed" && !dirtyFields.has("sampling_rate_hz") ? MIXED_VALUE_PLACEHOLDER : "Hz"}
                                value={values.sampling_rate_hz}
                                onChange={(v) => setField("sampling_rate_hz", v == null ? null : Number(v))}
                            />
                            {fieldErrors.sampling_rate_hz ? (
                                <div className="batch-edit-error-text">{fieldErrors.sampling_rate_hz}</div>
                            ) : null}
                        </div>
                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Bit Depth"
                                isMixed={summaries.bit_depth.kind === "mixed"}
                                isDirty={dirtyFields.has("bit_depth")}
                                onReset={() => resetField("bit_depth")}
                            />
                            <InputNumber
                                style={{ width: "100%" }}
                                min={1}
                                placeholder={summaries.bit_depth.kind === "mixed" && !dirtyFields.has("bit_depth") ? MIXED_VALUE_PLACEHOLDER : "Bits"}
                                value={values.bit_depth}
                                onChange={(v) => setField("bit_depth", v == null ? null : Number(v))}
                            />
                        </div>
                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Channels"
                                isMixed={summaries.channel_num.kind === "mixed"}
                                isDirty={dirtyFields.has("channel_num")}
                                onReset={() => resetField("channel_num")}
                            />
                            <InputNumber
                                style={{ width: "100%" }}
                                min={1}
                                placeholder={summaries.channel_num.kind === "mixed" && !dirtyFields.has("channel_num") ? MIXED_VALUE_PLACEHOLDER : "Count"}
                                value={values.channel_num}
                                onChange={(v) => setField("channel_num", v == null ? null : Number(v))}
                            />
                        </div>
                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Duration (s)"
                                required
                                isMixed={summaries.duration_s.kind === "mixed"}
                                isDirty={dirtyFields.has("duration_s")}
                                onReset={() => resetField("duration_s")}
                            />
                            <InputNumber
                                style={{ width: "100%" }}
                                min={0}
                                step={0.1}
                                status={fieldErrors.duration_s ? "error" : undefined}
                                placeholder={summaries.duration_s.kind === "mixed" && !dirtyFields.has("duration_s") ? MIXED_VALUE_PLACEHOLDER : "Seconds"}
                                value={values.duration_s}
                                onChange={(v) => setField("duration_s", v == null ? null : Number(v))}
                            />
                            {fieldErrors.duration_s ? (
                                <div className="batch-edit-error-text">{fieldErrors.duration_s}</div>
                            ) : null}
                        </div>
                    </>
                )}

                {!hasPhotoMedia && (
                    <>
                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Duty Rec (s)"
                                isMixed={summaries.duty_cycle_recording.kind === "mixed"}
                                isDirty={dirtyFields.has("duty_cycle_recording")}
                                onReset={() => resetField("duty_cycle_recording")}
                            />
                            <InputNumber
                                style={{ width: "100%" }}
                                min={0}
                                placeholder={summaries.duty_cycle_recording.kind === "mixed" && !dirtyFields.has("duty_cycle_recording") ? MIXED_VALUE_PLACEHOLDER : "Seconds"}
                                value={values.duty_cycle_recording}
                                onChange={(v) => setField("duty_cycle_recording", v == null ? null : Number(v))}
                            />
                        </div>

                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Duty Period (s)"
                                isMixed={summaries.duty_cycle_period.kind === "mixed"}
                                isDirty={dirtyFields.has("duty_cycle_period")}
                                onReset={() => resetField("duty_cycle_period")}
                            />
                            <InputNumber
                                style={{ width: "100%" }}
                                min={0}
                                placeholder={summaries.duty_cycle_period.kind === "mixed" && !dirtyFields.has("duty_cycle_period") ? MIXED_VALUE_PLACEHOLDER : "Seconds"}
                                value={values.duty_cycle_period}
                                onChange={(v) => setField("duty_cycle_period", v == null ? null : Number(v))}
                            />
                        </div>
                    </>
                )}

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="License"
                        labelExtra={
                            <a
                                href={LICENSE_CHOOSER_URL}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="form-drawer-label-external-link"
                                title="Creative Commons license chooser"
                                aria-label="Open Creative Commons license chooser"
                            >
                                <ExternalLink size={14} aria-hidden="true" />
                            </a>
                        }
                        isMixed={summaries.license_id.kind === "mixed"}
                        isDirty={dirtyFields.has("license_id")}
                        onReset={() => resetField("license_id")}
                    />
                    <Select
                        allowClear
                        showSearch
                        optionFilterProp="label"
                        placeholder={summaries.license_id.kind === "mixed" && !dirtyFields.has("license_id") ? MIXED_VALUE_PLACEHOLDER : "Select license"}
                        value={values.license_id ?? undefined}
                        onChange={(v) => setField("license_id", v ?? null)}
                        options={licenseOptions.map((l) => ({ label: l.name, value: l.license_id }))}
                    />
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
                        label="Note"
                        isMixed={summaries.note.kind === "mixed"}
                        isDirty={dirtyFields.has("note")}
                        onReset={() => resetField("note")}
                    />
                    <Input.TextArea
                        rows={3}
                        placeholder={summaries.note.kind === "mixed" && !dirtyFields.has("note") ? MIXED_VALUE_PLACEHOLDER : "Optional note"}
                        value={values.note ?? ""}
                        onChange={(e) => setField("note", e.target.value === "" ? null : e.target.value)}
                    />
                </div>

                <div className="batch-edit-field">
                    <BatchEditFieldHeader
                        label="Creator"
                        isMixed={summaries.creator_id.kind === "mixed"}
                        isDirty={dirtyFields.has("creator_id")}
                        onReset={() => resetField("creator_id")}
                    />
                    <CreatorSelect
                        allowClear
                        users={userOptions}
                        loading={creatorsLoading}
                        currentId={summaries.creator_id.kind === "same" ? summaries.creator_id.value : null}
                        currentName={records[0]?.creator_name}
                        placeholder={summaries.creator_id.kind === "mixed" && !dirtyFields.has("creator_id") ? MIXED_VALUE_PLACEHOLDER : undefined}
                        value={values.creator_id}
                        onChange={(value) => setField("creator_id", value)}
                    />
                </div>
            </div>
        </BatchEditDrawerShell>
    )
}
