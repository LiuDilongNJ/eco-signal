import type { Key } from "react"
import { annotationsApi } from "@/api/endpoints/annotations"
import { countLabel, deletionImpactMessage, useDeletionConfirmation } from "./useDeletionConfirmation"

export function useAnnotationDeletionConfirmation(projectId: number | null, scopeKey: Key | null) {
    return useDeletionConfirmation(projectId, scopeKey, async (ids, project, signal) => {
        const preview = await annotationsApi.getDeletionPreview(ids, project, signal)
        return {
            title: preview.annotation_count === 1 ? "Delete Annotation" : "Delete Annotations",
            text: deletionImpactMessage(countLabel(preview.annotation_count, "annotation"), [
                [preview.review_count, "associated review"],
                [preview.task_count, "associated task"],
            ]),
        }
    })
}
