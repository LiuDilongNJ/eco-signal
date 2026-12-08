import { render, screen, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { modelRunsApi, type ModelRunPublic } from "@/api/endpoints/modelRuns"
import { ModelRunDetailModal } from "./ModelRunDetailModal"

vi.mock("@/api/endpoints/modelRuns", async () => {
    const actual = await vi.importActual<typeof import("@/api/endpoints/modelRuns")>(
        "@/api/endpoints/modelRuns",
    )
    return {
        ...actual,
        modelRunsApi: {
            ...actual.modelRunsApi,
            getById: vi.fn(),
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

const SAMPLE_RUN: ModelRunPublic = {
    model_run_id: 42,
    model_id: 2,
    model_name: "BirdNET-Analyzer",
    model_version: "2.4",
    user_id: 7,
    username: "researcher",
    project_id: 10,
    queue_id: 101,
    parameters: {
        min_conf: 0.25,
        sensitivity: 1.0,
        overlap: 0.0,
    },
    status: "completed",
    media_count: 3,
    annotation_count: 14,
    started_at: "2026-12-08T01:00:00Z",
    ended_at: "2026-12-08T01:02:00Z",
    created_at: "2026-12-08T00:59:55Z",
    error: null,
}

describe("ModelRunDetailModal", () => {
    beforeEach(() => {
        vi.clearAllMocks()
        addOverlayRoot()
    })

    it("loads and renders model run metadata and parameters", async () => {
        vi.mocked(modelRunsApi.getById).mockResolvedValue(SAMPLE_RUN)

        render(
            <ModelRunDetailModal
                open
                modelRunId={42}
                projectId={10}
                onClose={vi.fn()}
            />,
        )

        expect(await screen.findByText("BirdNET-Analyzer")).toBeInTheDocument()
        expect(screen.getByText("Version 2.4 · Model #2")).toBeInTheDocument()
        expect(screen.getByText("researcher")).toBeInTheDocument()
        expect(screen.getByText("#101")).toBeInTheDocument()
        expect(screen.getByText("min_conf")).toBeInTheDocument()
        expect(screen.getByText("0.25")).toBeInTheDocument()
        expect(modelRunsApi.getById).toHaveBeenCalledWith(42, 10, true)
    })

    it("shows an error state when loading fails (e.g. 403)", async () => {
        vi.mocked(modelRunsApi.getById).mockRejectedValue(
            new Error("Not authorized to view this model run"),
        )

        render(
            <ModelRunDetailModal
                open
                modelRunId={99}
                projectId={10}
                onClose={vi.fn()}
            />,
        )

        expect(await screen.findByText("Unable to load model run")).toBeInTheDocument()
        expect(screen.getByText("Not authorized to view this model run")).toBeInTheDocument()
        await waitFor(() => {
            expect(modelRunsApi.getById).toHaveBeenCalledWith(99, 10, true)
        })
    })
})
