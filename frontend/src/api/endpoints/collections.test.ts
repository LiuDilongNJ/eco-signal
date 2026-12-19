import { describe, expect, it, vi } from "vitest"
import { collectionsApi } from "./collections"

const client = vi.hoisted(() => ({ get: vi.fn(), patch: vi.fn() }))
vi.mock("../client", () => ({ apiClient: client }))

describe("Collection creator requests", () => {
    it("uses the same project for candidate lookup and single edits", async () => {
        const users = [{ user_id: 9, name: "Alex" }]
        client.get.mockResolvedValueOnce({ code: 0, data: users })
        expect(await collectionsApi.getCreatorOptions("2", 15)).toEqual(users)
        expect(client.get).toHaveBeenCalledWith("/v1/collections/creator-options", {
            params: { collection_ids: "2", project_id: 15 },
        })
        await collectionsApi.updateCollection(2, { creator_id: 9 }, 15)
        expect(client.patch).toHaveBeenCalledWith("/v1/collections/2", { creator_id: 9 }, {
            params: { project_id: 15 },
        })
    })

    it("supports editing a batch across projects", async () => {
        const payload = { collection_ids: [2, 3], updates: { creator_id: 9 } }
        client.patch.mockResolvedValueOnce({ code: 0, data: { updated_count: 2 } })
        expect(await collectionsApi.batchUpdate(payload)).toEqual({ updated_count: 2 })
        expect(client.patch).toHaveBeenCalledWith("/v1/collections", payload, {
            params: { project_id: undefined },
        })
    })
})
