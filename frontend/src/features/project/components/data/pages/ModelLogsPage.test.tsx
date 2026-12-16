import { act, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { modelRunsApi, type ModelRunPublic } from "@/api/endpoints/modelRuns"
import { useProjectStore } from "../../../stores/useProjectStore"
import { ModelLogsPage } from "./ModelLogsPage"

vi.mock("@/api/endpoints/modelRuns", async () => {
    const actual = await vi.importActual<typeof import("@/api/endpoints/modelRuns")>(
        "@/api/endpoints/modelRuns",
    )
    return {
        ...actual,
        modelRunsApi: {
            ...actual.modelRunsApi,
            getList: vi.fn(),
            getById: vi.fn(),
            deleteBatch: vi.fn(),
            previewAnnotationDeletion: vi.fn(),
            deleteAnnotations: vi.fn(),
            exportCsv: vi.fn(),
        },
    }
})

function addOverlayRoot() {
    let overlay = document.getElementById(APP_OVERLAY_ROOT_ID)
    if (!overlay) {
        overlay = document.createElement("div")
        overlay.id = APP_OVERLAY_ROOT_ID
        document.body.append(overlay)
    }
    return overlay
}

const RUN_ROW: ModelRunPublic = {
    model_run_id: 77,
    model_id: null,
    model_name: "roi_detector",
    model_version: "1.0.0",
    user_id: 1,
    username: "admin",
    project_id: 5,
    queue_id: null,
    parameters: { min_freq: 1000, max_freq: 8000 },
    status: "completed",
    media_count: 2,
    annotation_count: 6,
    started_at: "2026-12-08T01:00:00Z",
    ended_at: "2026-12-08T01:00:05Z",
    created_at: "2026-12-08T00:59:59Z",
    error: null,
    capabilities: {
        delete: true,
        delete_annotations: true,
    },
}

describe("ModelLogsPage", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
        act(() => {
            useProjectStore.setState({
                projects: [{ id: 5, name: "Project Five" }],
                currentProjectId: 5,
                currentCollectionId: "all",
            })
        })
    })

    afterEach(() => {
        act(() => {
            useProjectStore.setState({
                projects: [],
                currentProjectId: null,
                currentCollectionId: null,
            })
        })
    })

    it("renders model run rows and opens the detail modal", async () => {
        vi.mocked(modelRunsApi.getList).mockResolvedValue({
            code: 0,
            message: "success",
            data: [RUN_ROW],
            page_info: { total: 1, page: 1, page_size: 20, total_pages: 1 },
        })

        const { container } = render(<ModelLogsPage />)

        expect(container.querySelector("svg.lucide-bot")).not.toBeNull()
        expect(container.querySelector("svg.lucide-cpu")).toBeNull()

        const runLink = await screen.findByRole("button", { name: "#77" })
        await userEvent.click(runLink)

        expect(await screen.findByText("Model Run #77")).toBeInTheDocument()
        expect(screen.getByText("min_freq")).toBeInTheDocument()
        expect(screen.getByText("1000")).toBeInTheDocument()
        const detailDialog = screen.getByRole("dialog")
        expect(detailDialog.querySelector("svg.lucide-bot")).not.toBeNull()
        expect(detailDialog.querySelector("svg.lucide-cpu")).toBeNull()
    })

    it("previews and deletes annotations for selected model runs", async () => {
        vi.mocked(modelRunsApi.getList).mockResolvedValue({
            code: 0,
            message: "success",
            data: [RUN_ROW],
            page_info: { total: 1, page_size: 20, page: 1, total_pages: 1 },
        })
        vi.mocked(modelRunsApi.previewAnnotationDeletion).mockResolvedValue({
            annotation_count: 6,
            review_count: 2,
            task_count: 1,
        })
        vi.mocked(modelRunsApi.deleteAnnotations).mockResolvedValue({ deleted_count: 6 })

        render(<ModelLogsPage />)

        await screen.findByRole("button", { name: "#77" })

        const checkboxes = screen.getAllByRole("checkbox")
        const rowCheckbox = checkboxes[checkboxes.length - 1]
        if (!rowCheckbox) throw new Error("Row checkbox not found")
        await userEvent.click(rowCheckbox)

        const deleteAnnBtn = screen.getByRole("button", { name: /Delete Annotations/i })
        expect(deleteAnnBtn).toBeEnabled()
        await userEvent.click(deleteAnnBtn)

        await waitFor(() => {
            expect(modelRunsApi.previewAnnotationDeletion).toHaveBeenCalledWith([77], 5)
        })

        expect(await screen.findByText(/permanently delete 6 annotation\(s\)/i)).toBeInTheDocument()
        const dialog = screen.getByRole("dialog")
        await userEvent.click(within(dialog).getByRole("button", { name: "Delete Annotations" }))

        await waitFor(() => {
            expect(modelRunsApi.deleteAnnotations).toHaveBeenCalledWith(77, 5)
        })
    })

    it("calls deleteBatch for selected model runs and surfaces blocked reasons", async () => {
        vi.mocked(modelRunsApi.getList).mockResolvedValue({
            code: 0,
            message: "success",
            data: [RUN_ROW],
            page_info: { total: 1, page: 1, page_size: 20, total_pages: 1 },
        })
        vi.mocked(modelRunsApi.deleteBatch).mockResolvedValue({
            deleted_ids: [],
            blocked_ids: [77],
            blocked_reasons: {
                "77": "Cannot delete model run #77 while 6 linked annotation(s) still exist.",
            },
            unavailable_ids: [],
        })

        render(<ModelLogsPage />)

        await screen.findByRole("button", { name: "#77" })

        const checkboxes = screen.getAllByRole("checkbox")
        const rowCheckbox = checkboxes[checkboxes.length - 1]
        if (!rowCheckbox) throw new Error("Row checkbox not found")
        await userEvent.click(rowCheckbox)

        const toolbarDeleteBtn = screen.getByRole("button", { name: /^Delete$/i })
        await userEvent.click(toolbarDeleteBtn)

        const confirmDialog = await screen.findByRole("dialog")
        await userEvent.click(within(confirmDialog).getByRole("button", { name: /^Delete$/i }))

        await waitFor(() => {
            expect(modelRunsApi.deleteBatch).toHaveBeenCalledWith([77], 5)
        })
    })
})
