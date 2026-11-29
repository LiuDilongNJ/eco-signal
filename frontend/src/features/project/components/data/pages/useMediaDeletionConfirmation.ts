import { useState, type Key } from "react"
import { mediaApi } from "@/api/endpoints/media"
import { message } from "@/components/ui"
import { countLabel, deletionImpactMessage, useDeletionConfirmation } from "../../modals/useDeletionConfirmation"

export function useMediaDeletionConfirmation(
    projectId: number | null,
    collectionId: Key | null,
    mediaType: "audio" | "photo",
    refresh: () => void,
) {
    const [deleting, setDeleting] = useState(false)
    const noun = mediaType === "audio" ? "recording" : "photo"
    const deletion = useDeletionConfirmation(projectId, collectionId, async (ids, project, signal) => {
        const preview = await mediaApi.getDeletionPreview(ids, project, signal)
        const text = deletionImpactMessage(countLabel(preview.media_count, noun), [
            [preview.annotation_count, "associated annotation"],
            [preview.review_count, "associated review"],
            [preview.task_count, "associated task"],
        ])
        const sharedNotice = preview.shared_media_count > 0
            ? ` The ${countLabel(preview.shared_media_count, `shared ${noun}`)} will be removed from all linked projects.`
            : ""
        const label = mediaType === "audio" ? "Recording" : "Photo"
        return {
            title: `Delete ${preview.media_count === 1 ? label : label + "s"}`,
            text: text + sharedNotice,
        }
    })

    async function deleteSelected(ids: number[], project: number) {
        setDeleting(true)
        const hide = message.loading(`Deleting ${countLabel(ids.length, noun)}...`, 0)
        let deleted = 0
        try {
            for (const id of ids) {
                await mediaApi.deleteMedia(id, project)
                deleted += 1
            }
            message.success(`Deleted ${countLabel(deleted, noun)}.`)
        } catch (error: unknown) {
            const detail = error instanceof Error ? error.message : "Delete failed."
            message.error(`Deleted ${deleted} of ${ids.length}. ${detail}`)
        } finally {
            hide()
            setDeleting(false)
            refresh()
        }
    }

    return {
        dialog: deletion.dialog,
        pending: deletion.pending || deleting,
        requestDeletion: (keys: Key[]) => {
            if (!deleting) void deletion.prepareDeletion(keys, deleteSelected)
        },
    }
}
