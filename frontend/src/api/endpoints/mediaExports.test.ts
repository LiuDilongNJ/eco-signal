import { beforeEach, describe, expect, it, vi } from "vitest"
import { mediaApi } from "./media"

const { download } = vi.hoisted(() => ({ download: vi.fn() }))
vi.mock("../client", () => ({ apiClient: { download } }))

describe("media table CSV", () => {
    beforeEach(() => vi.clearAllMocks())

    it.each(["audio", "photo"] as const)("preserves %s filters and omits page bounds", (mediaType) => {
        const filters = {
            project_id: 15,
            collection_id: 4,
            media_type: mediaType,
            name: "Field",
            size_b: "0,1200",
            label_name: "reviewed",
            order_by: "name",
            order_dir: "desc" as const,
        }
        const exportCsv = mediaType === "audio" ? mediaApi.exportAudioCsv : mediaApi.exportPhotoCsv
        exportCsv({ ...filters, page: 3, page_size: 10 })
        expect(download).toHaveBeenCalledWith(`/v1/${mediaType}s/exports`, { params: filters })
    })
})
