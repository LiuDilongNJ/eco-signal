import { act, render, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { indexLogsApi } from "@/api/endpoints/indexLogs"
import { useProjectStore } from "../../../stores/useProjectStore"
import { IndexLogsPage } from "./IndexLogsPage"

vi.mock("@/api/endpoints/indexLogs", async () => {
    const actual = await vi.importActual<typeof import("@/api/endpoints/indexLogs")>(
        "@/api/endpoints/indexLogs",
    )
    return {
        ...actual,
        indexLogsApi: {
            ...actual.indexLogsApi,
            getList: vi.fn(),
        },
    }
})

describe("IndexLogsPage", () => {
    beforeEach(() => {
        vi.clearAllMocks()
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

    it("uses the Sigma icon in the page header", async () => {
        vi.mocked(indexLogsApi.getList).mockResolvedValue({
            code: 0,
            message: "success",
            data: [],
            page_info: { total: 0, page: 1, page_size: 20, total_pages: 1 },
        })

        const { container } = render(
            <MemoryRouter>
                <IndexLogsPage />
            </MemoryRouter>,
        )

        expect(container.querySelector("svg.lucide-sigma")).not.toBeNull()
        expect(container.querySelector("svg.lucide-scroll-text")).toBeNull()
        await waitFor(() => expect(indexLogsApi.getList).toHaveBeenCalled())
    })
})
