import { useEffect, useState } from "react"
import { collectionsApi } from "@/api/endpoints/collections"
import type { UserOption } from "@/api/endpoints/users"
import { Select, message } from "@/components/ui"

type CreatorProps = {
    id?: string
    currentId?: number | null
    currentName?: string | null
    value?: number | null
    onChange?: (value: number | null) => void
    placeholder?: string
}

type CreatorSelectProps = CreatorProps & {
    users: UserOption[]
    loading?: boolean
    allowClear?: boolean
}

export function CreatorSelect({
    id, users, loading, allowClear, currentId, currentName, value, onChange, placeholder,
}: CreatorSelectProps) {
    const candidates = users.map((user) => ({
        value: user.user_id,
        label: user.name.trim() || `#${user.user_id}`,
        disabled: false,
    }))
    // Keep attribution visible independently of eligibility for a new assignment.
    if (currentId != null && !candidates.some((item) => item.value === currentId)) {
        candidates.unshift({ value: currentId, label: currentName?.trim() || `#${currentId}`, disabled: true })
    }
    const counts = new Map<string, number>()
    for (const { label } of candidates) counts.set(label, (counts.get(label) ?? 0) + 1)
    const options = candidates.map((item) => ({
        ...item,
        label: counts.get(item.label) === 1 ? item.label : `${item.label} (#${item.value})`,
    }))

    return (
        <Select
            id={id}
            aria-label="Creator"
            className="form-drawer-select"
            classNames={{ popup: { root: "form-drawer-select-popup" } }}
            showSearch
            optionFilterProp="label"
            placeholder={placeholder ?? "Select creator"}
            loading={loading}
            disabled={loading || !users.length}
            allowClear={allowClear}
            options={options}
            optionRender={({ data }) => data.disabled ? (
                <span className="creator-select-current-only">
                    <span>{data.label}</span>
                    <span>Current only</span>
                </span>
            ) : data.label}
            value={value ?? undefined}
            onChange={(next) => onChange?.(next ?? null)}
        />
    )
}

export function CollectionCreatorSelect({
    open, collectionIds, projectId, ...props
}: CreatorProps & { open: boolean; collectionIds: number[]; projectId?: number }) {
    const [users, setUsers] = useState<UserOption[]>([])
    const [loading, setLoading] = useState(false)
    const ids = collectionIds.join(",")
    useEffect(() => {
        if (!open || !ids) return
        let active = true
        setUsers([])
        setLoading(true)
        collectionsApi.getCreatorOptions(ids, projectId)
            .then((options) => {
                if (active) setUsers(options)
            })
            .catch(() => {
                if (active) message.error("Failed to load collection creators")
            })
            .finally(() => {
                if (active) setLoading(false)
            })
        return () => { active = false }
    }, [open, ids, projectId])

    return <CreatorSelect {...props} users={users} loading={loading} />
}
