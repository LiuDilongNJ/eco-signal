import { useMemo, useState } from "react"
import { ColorPicker, Input, Select, message } from "@/components/ui"
import { usersApi } from "../../../../api/endpoints/users"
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

export interface BatchEditUserRecord {
    user_id: number
    active?: boolean | string
    color?: string | null
}

type UserBatchValues = {
    active: boolean | null
    color: string | null
}

export interface BatchEditUserDrawerProps {
    open: boolean
    currentUserId?: number | null
    userIds: number[]
    records: BatchEditUserRecord[]
    onClose: () => void
    onSuccess?: () => void
}

export function BatchEditUserDrawer({
    open,
    currentUserId,
    userIds,
    records,
    onClose,
    onSuccess,
}: BatchEditUserDrawerProps) {
    const [saving, setSaving] = useState(false)

    const summaries = useMemo(() => ({
        active: summarizeBatchField(records, (r) => parseBatchBoolean(r.active)),
        color: summarizeBatchField(records, (r) => r.color ?? null),
    }), [records])

    const { values, dirtyFields, setField, resetField } = useBatchEditState<UserBatchValues>(
        open,
        summaries,
    )

    const includesSelf = currentUserId != null && userIds.includes(currentUserId)
    const blockingSelfDeactivate = includesSelf && dirtyFields.has("active") && values.active === false
    const colorError = useMemo(() => {
        if (!dirtyFields.has("color")) return null
        if (!values.color || !/^#[0-9A-Fa-f]{6}$/.test(values.color.trim())) {
            return "Color must be a 6-digit hex code such as #3B82F6"
        }
        return null
    }, [dirtyFields, values.color])

    const handleSubmit = async () => {
        if (userIds.length === 0 || dirtyFields.size === 0 || blockingSelfDeactivate || colorError) return
        const updates = buildDirtyPayload(values, dirtyFields)
        setSaving(true)
        try {
            const res = await usersApi.batchUpdate({
                user_ids: userIds,
                updates,
            })
            message.success(`Successfully updated ${res.updated_count} user(s)`)
            onSuccess?.()
            onClose()
        } catch (err: unknown) {
            message.error(err instanceof Error ? err.message : "Failed to batch update users")
        } finally {
            setSaving(false)
        }
    }

    return (
        <BatchEditDrawerShell
            open={open}
            title={`Batch Edit Users (${userIds.length})`}
            saving={saving}
            dirtyCount={dirtyFields.size}
            disableApply={blockingSelfDeactivate || Boolean(colorError)}
            banner="Only modified fields are sent. Users outside your management scope cannot be edited."
            onClose={onClose}
            onSubmit={() => void handleSubmit()}
        >
            <div className="batch-edit-grid">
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
                {blockingSelfDeactivate ? (
                    <div className="batch-edit-error-text">
                        You cannot deactivate your own account in a batch update.
                    </div>
                ) : null}
            </div>

            <div className="batch-edit-field">
                <BatchEditFieldHeader
                    label="Color"
                    required
                    isMixed={summaries.color.kind === "mixed"}
                    isDirty={dirtyFields.has("color")}
                    onReset={() => resetField("color")}
                />
                <div className="batch-edit-color-row">
                    <ColorPicker
                        value={values.color || "#FFFFFF"}
                        disabledAlpha
                        onChange={(colorObj) => setField("color", colorObj.toHexString().toUpperCase())}
                    />
                    <Input
                        status={colorError ? "error" : undefined}
                        placeholder={summaries.color.kind === "mixed" && !dirtyFields.has("color") ? MIXED_VALUE_PLACEHOLDER : "#FFFFFF"}
                        value={values.color ?? ""}
                        maxLength={7}
                        onChange={(e) => setField("color", e.target.value === "" ? null : e.target.value)}
                    />
                </div>
                {colorError ? <div className="batch-edit-error-text">{colorError}</div> : null}
            </div>
            </div>
        </BatchEditDrawerShell>
    )
}
