import { beforeEach, describe, expect, it, vi } from "vitest"

const { get, patch, deleteRequest } = vi.hoisted(() => ({
    get: vi.fn(),
    patch: vi.fn(),
    deleteRequest: vi.fn(),
}))

vi.mock("../client", () => ({
    apiClient: {
        get,
        patch,
        delete: deleteRequest,
    },
}))

import { camerasApi } from "./cameras"

describe("camerasApi lens associations", () => {
    beforeEach(() => vi.clearAllMocks())

    it("maps options, incremental patch, and remove requests to the camera lens endpoints", () => {
        const patchBody = {
            camera_ids: [2],
            add_lens_ids: [9],
            remove_lens_ids: [5],
            notes_by_lens_id: { 9: "wide angle" },
        }

        camerasApi.getLensOptions([2, 3], { name: "50mm" })
        camerasApi.patchLenses(patchBody)
        camerasApi.removeLens(2, 9)

        expect(get).toHaveBeenCalledWith("/v1/cameras/lens-options", {
            params: { camera_ids: "2,3", name: "50mm" },
        })
        expect(patch).toHaveBeenCalledWith("/v1/cameras/lenses", patchBody)
        expect(deleteRequest).toHaveBeenCalledWith("/v1/cameras/2/lenses/9")
    })
})
