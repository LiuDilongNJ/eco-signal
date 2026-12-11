import { act, renderHook } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { filesApi } from "@/api/endpoints/files"
import { message } from "@/components/ui"
import { useMediaUploadQueue } from "./useMediaUploadQueue"

vi.mock("@/api/endpoints/files", () => ({
    filesApi: {
        batchInit: vi.fn(),
        uploadChunk: vi.fn(),
    },
}))

describe("useMediaUploadQueue", () => {
    beforeEach(() => {
        vi.clearAllMocks()
    })

    it("passes total batch size to batchInit and marks queued files as errored on 507", async () => {
        const errorSpy = vi.spyOn(message, "error").mockImplementation((() => undefined) as never)
        vi.mocked(filesApi.batchInit).mockRejectedValueOnce(
            new Error("Insufficient disk space for file upload batch: requires 200 B, only 50 B available.")
        )

        const { result } = renderHook(() => useMediaUploadQueue("audio", 12))
        const first = new File(["12345"], "a.wav", { type: "audio/wav" })
        const second = new File(["1234567"], "b.wav", { type: "audio/wav" })

        await act(async () => {
            await result.current.startUploads([first, second])
        })

        expect(filesApi.batchInit).toHaveBeenCalledWith(12, first.size + second.size)
        expect(filesApi.uploadChunk).not.toHaveBeenCalled()
        expect(errorSpy).toHaveBeenCalledWith(
            "Insufficient disk space for file upload batch: requires 200 B, only 50 B available."
        )
        expect(result.current.queueFiles).toHaveLength(2)
        expect(result.current.queueFiles.every((item) => item.status === "error")).toBe(true)
        expect(result.current.queueFiles[0]?.errorMessage).toContain("Insufficient disk space")
    })

    it("passes file_size_b when uploading chunks", async () => {
        vi.mocked(filesApi.batchInit).mockResolvedValueOnce({
            code: 200,
            message: "ok",
            data: { batch_id: "batch-1" },
        })
        vi.mocked(filesApi.uploadChunk).mockResolvedValueOnce({
            code: 200,
            message: "ok",
            data: {
                filename: "a.wav",
                uploaded_chunks: 1,
                total_chunks: 1,
                is_complete: true,
                file_upload_id: 99,
            },
        })

        const { result } = renderHook(() => useMediaUploadQueue("audio", 12))
        const file = new File(["123456"], "a.wav", { type: "audio/wav" })

        await act(async () => {
            await result.current.startUploads([file])
        })

        expect(filesApi.batchInit).toHaveBeenCalledWith(12, file.size)
        expect(filesApi.uploadChunk).toHaveBeenCalledWith(
            expect.objectContaining({
                filename: "a.wav",
                batch_id: "batch-1",
                file_size_b: file.size,
            })
        )
        expect(result.current.queueFiles[0]?.status).toBe("done")
        expect(result.current.queueFiles[0]?.file_upload_id).toBe(99)
    })
})
