import { useCallback, useEffect, useRef, useState } from "react"
import type { Key } from "react"
import { message } from "@/components/ui"

type ConfirmDeletion = (ids: number[], projectId: number) => void
type Preview = (ids: number[], projectId: number, signal: AbortSignal) => Promise<{
    title: string
    text: string
}>

export function countLabel(count: number, noun: string, plural = noun + "s"): string {
    return `${count} ${count === 1 ? noun : plural}`
}

export function deletionImpactMessage(subject: string, impacts: Array<[number, string]>): string {
    const labels = impacts.filter(([count]) => count > 0).map(([count, noun]) => countLabel(count, noun))
    const impactList = labels.length > 1 ? `${labels.slice(0, -1).join(", ")} and ${labels[labels.length - 1]}` : labels[0]
    return impactList
        ? `Deleting ${subject} will also delete ${impactList}. This action cannot be undone.`
        : `Are you sure you want to delete ${subject}? This action cannot be undone.`
}

export function useDeletionConfirmation(projectId: number | null, scopeKey: Key | null, preview: Preview) {
    const [pending, setPending] = useState(false)
    const [confirmation, setConfirmation] = useState<{
        projectId: number
        scopeKey: Key | null
        title: string
        text: string
        confirm: () => void
    } | null>(null)
    const request = useRef<AbortController | null>(null)
    const close = useCallback(() => setConfirmation(null), [])

    useEffect(() => {
        setPending(false)
        setConfirmation(null)
        return () => {
            request.current?.abort()
            request.current = null
        }
    }, [projectId, scopeKey])

    async function prepareDeletion(keys: Key[], onConfirm: ConfirmDeletion) {
        if (request.current || projectId == null) return
        const ids = [...new Set(keys.map(Number))].filter((id) => Number.isSafeInteger(id) && id > 0)
        if (ids.length === 0) return

        const controller = new AbortController()
        request.current = controller
        setPending(true)
        try {
            const { title, text } = await preview(ids, projectId, controller.signal)
            if (controller.signal.aborted) return
            setConfirmation({
                projectId,
                scopeKey,
                title,
                text,
                confirm: () => onConfirm(ids, projectId),
            })
        } catch (error: unknown) {
            if (!controller.signal.aborted) {
                message.error(error instanceof Error ? error.message : "Could not preview deletion.")
            }
        } finally {
            if (request.current === controller) {
                request.current = null
                setPending(false)
            }
        }
    }

    const open = confirmation != null && confirmation.projectId === projectId && confirmation.scopeKey === scopeKey
    return {
        pending,
        prepareDeletion,
        dialog: {
            open,
            title: confirmation?.title,
            message: confirmation?.text ?? "",
            confirmLabel: "Delete",
            variant: "danger" as const,
            onClose: close,
            onConfirm: () => { if (open) confirmation.confirm() },
        },
    }
}
