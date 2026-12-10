import { useMemo, useState } from "react"
import { Input, InputNumber, Select, message } from "@/components/ui"
import { BatchEditDrawerShell } from "../../project/components/modals/BatchEditDrawerShell"
import { BatchEditFieldHeader } from "../../project/components/modals/BatchEditFieldHeader"
import {
    MIXED_VALUE_PLACEHOLDER,
    buildDirtyPayload,
    summarizeBatchField,
    useBatchEditState,
    type BatchFieldSummary,
} from "../../project/components/modals/batchEditUtils"

export interface SettingsBatchFieldSpec {
    key: string
    label: string
    kind: "text" | "integer" | "select"
    required?: boolean
    maxLength?: number
    placeholder?: string
    helpText?: string
    options?: Array<{ label: string; value: string }>
}

export interface BatchEditSettingsDrawerProps {
    open: boolean
    title: string
    width?: number
    banner: string
    fields: readonly SettingsBatchFieldSpec[]
    records: readonly Record<string, unknown>[]
    successLabel: string
    onSubmit: (updates: Record<string, unknown>) => Promise<number>
    onClose: () => void
    onSuccess?: () => void
}

function normalizeTextValue(raw: unknown): string | null {
    if (raw === undefined || raw === null) return null
    const str = String(raw).trim()
    return str === "" ? null : str
}

function normalizeIntValue(raw: unknown): number | null {
    if (raw === undefined || raw === null || raw === "") return null
    const parsed = Number(raw)
    return Number.isFinite(parsed) ? Math.trunc(parsed) : null
}

/** Shared batch-edit drawer for declarative Settings tables. */
export function BatchEditSettingsDrawer({
    open,
    title,
    width = 480,
    banner,
    fields,
    records,
    successLabel,
    onSubmit,
    onClose,
    onSuccess,
}: BatchEditSettingsDrawerProps) {
    const [saving, setSaving] = useState(false)

    const summaries = useMemo(() => {
        const result: Record<string, BatchFieldSummary<string | number | null>> = {}
        for (const field of fields) {
            result[field.key] = summarizeBatchField(records, (record) => {
                const raw = record[field.key]
                return field.kind === "integer"
                    ? normalizeIntValue(raw)
                    : normalizeTextValue(raw)
            })
        }
        return result
    }, [fields, records])

    const { values, dirtyFields, setField, resetField } = useBatchEditState<
        Record<string, string | number | null>
    >(open, summaries)

    const fieldErrors = useMemo(() => {
        const errors: Record<string, string | null> = {}
        for (const field of fields) {
            if (!field.required || !dirtyFields.has(field.key)) {
                errors[field.key] = null
                continue
            }
            const value = values[field.key]
            const empty =
                value == null ||
                (typeof value === "string" && value.trim() === "")
            errors[field.key] = empty
                ? `${field.label} is required; click Reset to keep unchanged`
                : null
        }
        return errors
    }, [dirtyFields, fields, values])

    const hasValidationErrors = Object.values(fieldErrors).some(Boolean)

    const handleSubmit = async () => {
        if (records.length === 0 || dirtyFields.size === 0 || hasValidationErrors) return
        const updates = buildDirtyPayload(values, dirtyFields) as Record<string, unknown>
        for (const field of fields) {
            if (field.kind === "text" && field.key in updates && typeof updates[field.key] === "string") {
                const trimmed = String(updates[field.key]).trim()
                updates[field.key] = trimmed === "" ? null : trimmed
            }
        }
        setSaving(true)
        try {
            const updatedCount = await onSubmit(updates)
            message.success(`Successfully updated ${updatedCount} ${successLabel}`)
            onSuccess?.()
            onClose()
        } catch (err: unknown) {
            message.error(err instanceof Error ? err.message : `Failed to batch update ${successLabel}`)
        } finally {
            setSaving(false)
        }
    }

    return (
        <BatchEditDrawerShell
            open={open}
            title={title}
            width={width}
            themeScope="appDefault"
            saving={saving}
            dirtyCount={dirtyFields.size}
            disableApply={hasValidationErrors}
            banner={banner}
            onClose={onClose}
            onSubmit={() => void handleSubmit()}
        >
            <div className="batch-edit-grid">
                {fields.map((field) => {
                    const summary = summaries[field.key] ?? { kind: "same" as const, value: null }
                    const isMixed = summary.kind === "mixed"
                    const isDirty = dirtyFields.has(field.key)
                    const errorText = fieldErrors[field.key]
                    const placeholder =
                        isMixed && !isDirty
                            ? MIXED_VALUE_PLACEHOLDER
                            : (field.placeholder ?? (field.kind === "select" ? "Select" : `Enter ${field.label.toLowerCase()}`))

                    return (
                        <div key={field.key} className="batch-edit-field">
                            <BatchEditFieldHeader
                                label={field.label}
                                required={field.required}
                                helpText={field.helpText}
                                isMixed={isMixed}
                                isDirty={isDirty}
                                onReset={() => resetField(field.key)}
                            />
                            {field.kind === "select" ? (
                                <Select
                                    allowClear={!field.required}
                                    placeholder={placeholder}
                                    value={values[field.key] != null ? String(values[field.key]) : undefined}
                                    onChange={(nextVal) =>
                                        setField(field.key, nextVal == null ? null : String(nextVal))
                                    }
                                    options={field.options ?? []}
                                />
                            ) : field.kind === "integer" ? (
                                <InputNumber
                                    style={{ width: "100%" }}
                                    precision={0}
                                    status={errorText ? "error" : undefined}
                                    placeholder={placeholder}
                                    value={
                                        typeof values[field.key] === "number"
                                            ? (values[field.key] as number)
                                            : null
                                    }
                                    onChange={(nextVal) =>
                                        setField(field.key, nextVal == null ? null : Math.trunc(Number(nextVal)))
                                    }
                                />
                            ) : (
                                <Input
                                    allowClear={!field.required}
                                    maxLength={field.maxLength}
                                    status={errorText ? "error" : undefined}
                                    placeholder={placeholder}
                                    value={values[field.key] != null ? String(values[field.key]) : ""}
                                    onChange={(e) =>
                                        setField(
                                            field.key,
                                            e.target.value === "" ? null : e.target.value,
                                        )
                                    }
                                />
                            )}
                            {errorText ? <div className="batch-edit-error-text">{errorText}</div> : null}
                        </div>
                    )
                })}
            </div>
        </BatchEditDrawerShell>
    )
}
