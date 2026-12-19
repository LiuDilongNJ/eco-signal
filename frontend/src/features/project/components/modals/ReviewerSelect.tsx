import { useEffect, useState } from "react"
import { reviewsApi } from "@/api/endpoints/reviews"
import type { FilterOptionUser } from "@/api/utils"
import { Select, message } from "@/components/ui"

interface ReviewerSelectProps {
    id?: string
    open: boolean
    projectId: number | null
    annotationIds: number[]
    currentId?: number | null
    currentName?: string | null
    placeholder?: string
    value?: number | null
    onChange?: (value: number) => void
}

export function ReviewerSelect({
    id, open, projectId, annotationIds, currentId, currentName, placeholder, value, onChange,
}: ReviewerSelectProps) {
    const [users, setUsers] = useState<FilterOptionUser[]>([])
    const [loading, setLoading] = useState(false)
    const ids = [...new Set(annotationIds)].join(",")

    useEffect(() => {
        if (!open || !projectId || !ids) return
        let active = true
        setUsers([])
        setLoading(true)
        reviewsApi.getReviewerOptions(projectId, ids)
            .then((options) => {
                if (active) setUsers(options)
            })
            .catch((err: unknown) => {
                if (active) message.error(err instanceof Error ? err.message : "Failed to load reviewers")
            })
            .finally(() => {
                if (active) setLoading(false)
            })
        return () => { active = false }
    }, [open, projectId, ids])

    const counts = new Map<string, number>()
    for (const { name } of users) counts.set(name, (counts.get(name) ?? 0) + 1)
    const options = users.map(({ user_id, name }) => ({
        value: user_id,
        label: counts.get(name) === 1 ? name : `${name} (#${user_id})`,
        disabled: false,
    }))
    // Keep the original name visible even when the reviewer is no longer eligible.
    if (currentId != null && !users.some((user) => user.user_id === currentId)) {
        options.unshift({ value: currentId, label: currentName || `#${currentId}`, disabled: true })
    }

    return (
        <Select
            id={id}
            aria-label="Reviewer"
            showSearch
            optionFilterProp="label"
            placeholder={placeholder ?? "Select reviewer"}
            loading={loading}
            value={value ?? undefined}
            options={options}
            onChange={onChange}
        />
    )
}
