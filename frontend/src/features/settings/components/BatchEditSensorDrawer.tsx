import { useEffect, useMemo, useState } from "react"
import { Input, Select, message } from "@/components/ui"
import { camerasApi } from "@/api/endpoints/cameras"
import { fetchLensListAll } from "@/api/endpoints/lenses"
import { fetchMicrophoneListAll, microphonesApi } from "@/api/endpoints/microphones"
import { recordersApi } from "@/api/endpoints/recorders"
import { sensorsApi } from "@/api/endpoints/sensors"
import { BatchEditDrawerShell } from "../../project/components/modals/BatchEditDrawerShell"
import { BatchEditFieldHeader } from "../../project/components/modals/BatchEditFieldHeader"
import {
    MIXED_VALUE_PLACEHOLDER,
    buildDirtyPayload,
    summarizeBatchField,
    useBatchEditState,
} from "../../project/components/modals/batchEditUtils"

export interface BatchEditSensorRecord {
    sensor_id?: number
    id?: number
    sensor_type?: string | null
    recorder_id?: number | null
    recorder_name?: string | null
    microphone_id?: number | null
    microphone_name?: string | null
    camera_id?: number | null
    camera_name?: string | null
    lens_id?: number | null
    lens_name?: string | null
    description?: string | null
}

type SensorBatchValues = {
    recorder_id: number | null
    microphone_id: number | null
    camera_id: number | null
    lens_id: number | null
    description: string | null
}

type IdLabelOption = { value: number; label: string }

export interface BatchEditSensorDrawerProps {
    open: boolean
    sensorIds: number[]
    records: BatchEditSensorRecord[]
    onClose: () => void
    onSuccess?: () => void
}

function mergeSampleOption(
    options: IdLabelOption[],
    id: number | null | undefined,
    name: string | null | undefined,
    prefix: string,
): IdLabelOption[] {
    if (id == null || options.some((opt) => opt.value === id)) return options
    return [{ value: id, label: name?.trim() || `${prefix} #${id}` }, ...options]
}

export function BatchEditSensorDrawer({
    open,
    sensorIds,
    records,
    onClose,
    onSuccess,
}: BatchEditSensorDrawerProps) {
    const [saving, setSaving] = useState(false)
    const [recorderOptions, setRecorderOptions] = useState<IdLabelOption[]>([])
    const [microphoneOptions, setMicrophoneOptions] = useState<IdLabelOption[]>([])
    const [cameraOptions, setCameraOptions] = useState<IdLabelOption[]>([])
    const [lensOptions, setLensOptions] = useState<IdLabelOption[]>([])

    const sensorKind = useMemo<"audio" | "photo" | "mixed">(() => {
        const kinds = new Set(
            records
                .map((r) => String(r.sensor_type ?? "").trim().toLowerCase())
                .filter(Boolean),
        )
        if (kinds.size === 1) {
            if (kinds.has("photo")) return "photo"
            if (kinds.has("audio")) return "audio"
        }
        return kinds.size > 1 ? "mixed" : "audio"
    }, [records])

    const summaries = useMemo(() => ({
        recorder_id: summarizeBatchField(records, (r) => r.recorder_id ?? null),
        microphone_id: summarizeBatchField(records, (r) => r.microphone_id ?? null),
        camera_id: summarizeBatchField(records, (r) => r.camera_id ?? null),
        lens_id: summarizeBatchField(records, (r) => r.lens_id ?? null),
        description: summarizeBatchField(records, (r) => r.description ?? null),
    }), [records])

    const { values, dirtyFields, setField, resetField } = useBatchEditState<SensorBatchValues>(
        open,
        summaries,
    )

    useEffect(() => {
        if (!open || sensorKind !== "audio") return
        let cancelled = false

        recordersApi.getOptions()
            .then((res) => {
                if (cancelled) return
                const opts = (res.data ?? []).map((r) => ({
                    value: r.recorder_id,
                    label: r.name || `Recorder #${r.recorder_id}`,
                }))
                setRecorderOptions(opts)
            })
            .catch(() => {
                if (!cancelled) setRecorderOptions([])
            })

        return () => {
            cancelled = true
        }
    }, [open, sensorKind])

    useEffect(() => {
        if (!open || sensorKind !== "audio") return
        let cancelled = false

        const loadMics = async () => {
            try {
                if (values.recorder_id != null) {
                    const res = await microphonesApi.getOptions({ recorder_id: values.recorder_id })
                    const linked = (res.data ?? []).map((m) => ({
                        value: m.microphone_id,
                        label: m.name || `Microphone #${m.microphone_id}`,
                    }))
                    if (!cancelled && linked.length > 0) {
                        setMicrophoneOptions(linked)
                        return
                    }
                }
                const allRes = await fetchMicrophoneListAll({ order_by: "name", order_dir: "asc" })
                if (!cancelled) {
                    setMicrophoneOptions(
                        allRes.data.map((m) => ({
                            value: m.microphone_id,
                            label: m.name || `Microphone #${m.microphone_id}`,
                        })),
                    )
                }
            } catch {
                if (!cancelled) setMicrophoneOptions([])
            }
        }
        void loadMics()

        return () => {
            cancelled = true
        }
    }, [open, sensorKind, values.recorder_id])

    useEffect(() => {
        if (!open || sensorKind !== "photo") return
        let cancelled = false

        camerasApi.list({ page: 1, page_size: 100, order_by: "name", order_dir: "asc" })
            .then((res) => {
                if (cancelled) return
                setCameraOptions(
                    (res.data ?? []).map((c) => ({
                        value: c.camera_id,
                        label: [c.name || `Camera #${c.camera_id}`, c.brand].filter(Boolean).join(" · "),
                    })),
                )
            })
            .catch(() => {
                if (!cancelled) setCameraOptions([])
            })

        return () => {
            cancelled = true
        }
    }, [open, sensorKind])

    useEffect(() => {
        if (!open || sensorKind !== "photo") return
        let cancelled = false

        const loadLenses = async () => {
            try {
                if (values.camera_id != null) {
                    const res = await camerasApi.get(values.camera_id)
                    const linked = (res.data?.lenses ?? []).map((l) => ({
                        value: l.lens_id,
                        label: l.name?.trim() || `Lens #${l.lens_id}`,
                    }))
                    if (!cancelled && linked.length > 0) {
                        setLensOptions(linked)
                        return
                    }
                }
                const allRes = await fetchLensListAll({ order_by: "name", order_dir: "asc" })
                if (!cancelled) {
                    setLensOptions(
                        allRes.data.map((l) => ({
                            value: l.lens_id,
                            label: [l.name || `Lens #${l.lens_id}`, l.brand].filter(Boolean).join(" · "),
                        })),
                    )
                }
            } catch {
                if (!cancelled) setLensOptions([])
            }
        }
        void loadLenses()

        return () => {
            cancelled = true
        }
    }, [open, sensorKind, values.camera_id])

    const sampleRecord = records[0]
    const hydratedRecorderOptions = useMemo(
        () =>
            mergeSampleOption(
                recorderOptions,
                summaries.recorder_id.kind === "same" ? summaries.recorder_id.value : null,
                sampleRecord?.recorder_name,
                "Recorder",
            ),
        [recorderOptions, sampleRecord?.recorder_name, summaries.recorder_id],
    )
    const hydratedMicrophoneOptions = useMemo(
        () =>
            mergeSampleOption(
                microphoneOptions,
                summaries.microphone_id.kind === "same" ? summaries.microphone_id.value : null,
                sampleRecord?.microphone_name,
                "Microphone",
            ),
        [microphoneOptions, sampleRecord?.microphone_name, summaries.microphone_id],
    )
    const hydratedCameraOptions = useMemo(
        () =>
            mergeSampleOption(
                cameraOptions,
                summaries.camera_id.kind === "same" ? summaries.camera_id.value : null,
                sampleRecord?.camera_name,
                "Camera",
            ),
        [cameraOptions, sampleRecord?.camera_name, summaries.camera_id],
    )
    const hydratedLensOptions = useMemo(
        () =>
            mergeSampleOption(
                lensOptions,
                summaries.lens_id.kind === "same" ? summaries.lens_id.value : null,
                sampleRecord?.lens_name,
                "Lens",
            ),
        [lensOptions, sampleRecord?.lens_name, summaries.lens_id],
    )

    const handleSubmit = async () => {
        if (sensorIds.length === 0 || dirtyFields.size === 0) return
        const updates = buildDirtyPayload(values, dirtyFields)
        setSaving(true)
        try {
            const res = await sensorsApi.batchUpdate({
                sensor_ids: sensorIds,
                updates,
            })
            message.success(`Successfully updated ${res.updated_count} sensor(s)`)
            onSuccess?.()
            onClose()
        } catch (err: unknown) {
            message.error(err instanceof Error ? err.message : "Failed to batch update sensors")
        } finally {
            setSaving(false)
        }
    }

    return (
        <BatchEditDrawerShell
            open={open}
            title={`Batch Edit Sensors (${sensorIds.length})`}
            themeScope="appDefault"
            saving={saving}
            dirtyCount={dirtyFields.size}
            bannerVariant={sensorKind === "mixed" ? "warning" : "default"}
            banner={
                sensorKind === "mixed"
                    ? "Selection includes both audio and photo sensors. Audio/photo device fields are hidden; only Description can be applied across mixed types."
                    : `Only modified fields are sent. Untouched fields remain unchanged across all ${sensorIds.length} selected sensor(s).`
            }
            onClose={onClose}
            onSubmit={() => void handleSubmit()}
        >
            <div className="batch-edit-grid">
                {sensorKind === "audio" && (
                    <>
                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Recorder"
                                required
                                isMixed={summaries.recorder_id.kind === "mixed"}
                                isDirty={dirtyFields.has("recorder_id")}
                                onReset={() => resetField("recorder_id")}
                            />
                            <Select
                                showSearch
                                optionFilterProp="label"
                                placeholder={summaries.recorder_id.kind === "mixed" && !dirtyFields.has("recorder_id") ? MIXED_VALUE_PLACEHOLDER : "Select recorder"}
                                value={values.recorder_id ?? undefined}
                                onChange={(v: number) => setField("recorder_id", v)}
                                options={hydratedRecorderOptions}
                            />
                        </div>

                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Microphone"
                                required
                                helpText="Missing recorder-microphone associations are linked automatically on apply."
                                isMixed={summaries.microphone_id.kind === "mixed"}
                                isDirty={dirtyFields.has("microphone_id")}
                                onReset={() => resetField("microphone_id")}
                            />
                            <Select
                                showSearch
                                optionFilterProp="label"
                                placeholder={summaries.microphone_id.kind === "mixed" && !dirtyFields.has("microphone_id") ? MIXED_VALUE_PLACEHOLDER : "Select microphone"}
                                value={values.microphone_id ?? undefined}
                                onChange={(v: number) => setField("microphone_id", v)}
                                options={hydratedMicrophoneOptions}
                            />
                        </div>
                    </>
                )}

                {sensorKind === "photo" && (
                    <>
                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Camera"
                                required
                                isMixed={summaries.camera_id.kind === "mixed"}
                                isDirty={dirtyFields.has("camera_id")}
                                onReset={() => resetField("camera_id")}
                            />
                            <Select
                                showSearch
                                optionFilterProp="label"
                                placeholder={summaries.camera_id.kind === "mixed" && !dirtyFields.has("camera_id") ? MIXED_VALUE_PLACEHOLDER : "Select camera"}
                                value={values.camera_id ?? undefined}
                                onChange={(v: number) => setField("camera_id", v)}
                                options={hydratedCameraOptions}
                            />
                        </div>

                        <div className="batch-edit-field">
                            <BatchEditFieldHeader
                                label="Lens"
                                required
                                helpText="Missing camera-lens associations are linked automatically on apply."
                                isMixed={summaries.lens_id.kind === "mixed"}
                                isDirty={dirtyFields.has("lens_id")}
                                onReset={() => resetField("lens_id")}
                            />
                            <Select
                                showSearch
                                optionFilterProp="label"
                                placeholder={summaries.lens_id.kind === "mixed" && !dirtyFields.has("lens_id") ? MIXED_VALUE_PLACEHOLDER : "Select lens"}
                                value={values.lens_id ?? undefined}
                                onChange={(v: number) => setField("lens_id", v)}
                                options={hydratedLensOptions}
                            />
                        </div>
                    </>
                )}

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
