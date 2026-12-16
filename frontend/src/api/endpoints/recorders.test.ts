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

import { recordersApi } from "./recorders"

describe("recordersApi microphone associations", () => {
    beforeEach(() => vi.clearAllMocks())

    it("maps options, incremental patch, and remove requests to the recorder microphone endpoints", () => {
        const patchBody = {
            recorder_ids: [4],
            add_microphone_ids: [8],
            remove_microphone_ids: [3],
            notes_by_microphone_id: { 8: "primary" },
        }

        recordersApi.getMicrophoneOptions([4, 5], { name: "SMM" })
        recordersApi.patchMicrophones(patchBody)
        recordersApi.removeMicrophone(4, 8)

        expect(get).toHaveBeenCalledWith("/v1/recorders/microphone-options", {
            params: { recorder_ids: "4,5", name: "SMM" },
        })
        expect(patch).toHaveBeenCalledWith("/v1/recorders/microphones", patchBody)
        expect(deleteRequest).toHaveBeenCalledWith("/v1/recorders/4/microphones/8")
    })
})
