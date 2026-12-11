import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router-dom"
import { describe, expect, it, vi } from "vitest"

import {
    collectionBundleExportsApi,
    type CollectionBundleExport,
} from "@/api/endpoints/collectionBundleExports"
import { dataImportsApi, type DataImportStatus } from "@/api/endpoints/dataImports"
import { APP_OVERLAY_ROOT_ID } from "@/providers/StageOverlayContext"
import { downloadFileFromUrl } from "@/utils/download"
import { ExportBundleDrawer, ImportBundleDrawer, formatBundleCounts } from "./CollectionBundleDrawers"

function addOverlayRoot() {
    const overlay = document.createElement("div")
    overlay.id = APP_OVERLAY_ROOT_ID
    document.body.append(overlay)
    return overlay
}

vi.mock("@/api/endpoints/dataImports", () => ({
    dataImportsApi: {
        create: vi.fn(),
        uploadChunk: vi.fn(),
        getStatus: vi.fn(),
    },
}))

vi.mock("@/api/endpoints/collectionBundleExports", () => ({
    collectionBundleExportsApi: {
        create: vi.fn(),
        list: vi.fn(),
        get: vi.fn(),
        createDownloadTicket: vi.fn(),
        getDownloadUrl: vi.fn(
            (exportId: string, ticket: string) =>
                `/api/v1/collection-bundle-exports/${exportId}/file?ticket=${encodeURIComponent(ticket)}`
        ),
    },
}))

vi.mock("@/utils/download", () => ({
    downloadFileFromUrl: vi.fn(),
}))

describe("ImportCollectionBundleDrawer verification & skip alerts", () => {
    it("renders drawer and file selector", () => {
        const overlay = addOverlayRoot()
        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        expect(screen.getByText("Import Bundle")).toBeInTheDocument()
        expect(screen.getByText("Select ZIP Bundle")).toBeInTheDocument()
        overlay.remove()
    })

    it("cancels import when Cancel is clicked on confirmation dialog", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(dataImportsApi.create).mockClear()

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "test-bundle.zip", {
            type: "application/zip",
        })
        fireEvent.change(fileInput, { target: { files: [file] } })

        const importButton = screen.getByRole("button", { name: /^import$/i })
        await userEvent.click(importButton)

        // Confirmation dialog appears
        expect(screen.getByText("Import Collection Bundle?")).toBeInTheDocument()
        expect(screen.getByText(/If this bundle is from an external or unsigned source/i)).toBeInTheDocument()

        // Click Cancel
        const cancelButton = screen.getByRole("button", { name: "Cancel" })
        await userEvent.click(cancelButton)

        expect(dataImportsApi.create).not.toHaveBeenCalled()
        overlay.remove()
    })

    it("displays 'Federation Verified' when signature_verified is true after confirmation", async () => {
        const overlay = addOverlayRoot()
        const mockStatus: DataImportStatus = {
            batch_id: "batch-1",
            project_id: 1,
            uploader_id: 1,
            file_upload_id: 1,
            status: "completed",
            error: null,
            summary_json: {
                project_id: 1,
                collection_id: 10,
                collection_uuid: "col-uuid-1",
                signature_verified: true,
                checksum_verified: true,
                created_counts: {
                    collections: 1,
                    project_links: 1,
                    sites: 1,
                    site_links: 1,
                    media: 2,
                    audio: 2,
                    photos: 0,
                    media_files: 2,
                    media_links: 2,
                    previews: 2,
                    annotations: 0,
                    reviews: 0,
                    labels: 0,
                    label_links: 0,
                },
                skipped_counts: {
                    collections: 0,
                    project_links: 0,
                    sites: 0,
                    site_links: 0,
                    media: 0,
                    audio: 0,
                    photos: 0,
                    media_files: 0,
                    media_links: 0,
                    previews: 0,
                    annotations: 0,
                    reviews: 0,
                    labels: 0,
                    label_links: 0,
                },
                conflicts: [],
                warnings: [],
            },
            queue_id: 123,
            cleanup_after: null,
            creation_date: "2026-09-20 12:00:00",
            update_date: "2026-09-20 12:00:00",
        }

        vi.mocked(dataImportsApi.create).mockResolvedValueOnce({
            data: { batch_id: "batch-1" },
        } as any)
        vi.mocked(dataImportsApi.uploadChunk).mockResolvedValue({
            data: {},
        } as any)
        vi.mocked(dataImportsApi.getStatus).mockResolvedValueOnce({
            data: mockStatus,
        } as any)

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "test-bundle.zip", {
            type: "application/zip",
        })
        fireEvent.change(fileInput, { target: { files: [file] } })

        const importButton = screen.getByRole("button", { name: /^import$/i })
        expect(importButton).toBeEnabled()
        await userEvent.click(importButton)

        // Confirm in dialog
        const confirmButton = screen.getByRole("button", { name: "Confirm & Import" })
        expect(confirmButton).toBeInTheDocument()
        await userEvent.click(confirmButton)

        await waitFor(() => {
            expect(screen.getByText("Federation Verified")).toBeInTheDocument()
        })
        expect(screen.queryByText(/already exist in this database/i)).not.toBeInTheDocument()
        expect(dataImportsApi.create).toHaveBeenCalledWith(1, file.size)

        overlay.remove()
    })

    it("displays 'Checksums Verified (Unsigned)' and duplicate skip alert when items already exist", async () => {
        const overlay = addOverlayRoot()
        const mockStatus: DataImportStatus = {
            batch_id: "batch-2",
            project_id: 1,
            uploader_id: 1,
            file_upload_id: 2,
            status: "completed",
            error: null,
            summary_json: {
                project_id: 1,
                collection_id: 10,
                collection_uuid: "col-uuid-1",
                signature_verified: false,
                checksum_verified: true,
                created_counts: {
                    collections: 0,
                    project_links: 0,
                    sites: 0,
                    site_links: 0,
                    media: 0,
                    audio: 0,
                    photos: 0,
                    media_files: 0,
                    media_links: 0,
                    previews: 0,
                    annotations: 0,
                    reviews: 0,
                    labels: 0,
                    label_links: 0,
                },
                skipped_counts: {
                    collections: 1,
                    project_links: 1,
                    sites: 1,
                    site_links: 1,
                    media: 2,
                    audio: 2,
                    photos: 0,
                    media_files: 2,
                    media_links: 2,
                    previews: 0,
                    annotations: 1,
                    reviews: 0,
                    labels: 0,
                    label_links: 0,
                },
                conflicts: [],
                warnings: [
                    {
                        resource_type: "collection",
                        identifier: "col-uuid-1",
                        message: "Collection 'Test' already exists in this database; existing collection was reused.",
                    },
                    {
                        resource_type: "media",
                        identifier: "",
                        message: "2 media item(s) already exist in this database and were skipped to prevent duplicate records.",
                    },
                ],
            },
            queue_id: 124,
            cleanup_after: null,
            creation_date: "2026-09-20 12:05:00",
            update_date: "2026-09-20 12:05:00",
        }

        vi.mocked(dataImportsApi.create).mockResolvedValueOnce({
            data: { batch_id: "batch-2" },
        } as any)
        vi.mocked(dataImportsApi.uploadChunk).mockResolvedValue({
            data: {},
        } as any)
        vi.mocked(dataImportsApi.getStatus).mockResolvedValueOnce({
            data: mockStatus,
        } as any)

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "duplicate-bundle.zip", {
            type: "application/zip",
        })
        fireEvent.change(fileInput, { target: { files: [file] } })

        const importButton = screen.getByRole("button", { name: /^import$/i })
        await userEvent.click(importButton)

        const confirmButton = screen.getByRole("button", { name: "Confirm & Import" })
        await userEvent.click(confirmButton)

        await waitFor(() => {
            expect(screen.getByText("Checksums Verified (Unsigned)")).toBeInTheDocument()
        })
        expect(screen.getByText("All bundle items already exist in this database")).toBeInTheDocument()
        expect(
            screen.getByText(/All collections, sites, media, and annotations in this bundle already exist in the target database/i)
        ).toBeInTheDocument()

        overlay.remove()
    })

    it("surfaces insufficient storage errors without uploading chunks", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(dataImportsApi.create).mockReset()
        vi.mocked(dataImportsApi.uploadChunk).mockReset()
        vi.mocked(dataImportsApi.create).mockRejectedValueOnce(
            new Error("Insufficient disk space for collection bundle import: requires 41.0 GB, only 15.0 GB available.")
        )

        render(
            <MemoryRouter>
                <ImportBundleDrawer
                    open
                    projectId={1}
                    onClose={vi.fn()}
                    onImported={vi.fn()}
                />
            </MemoryRouter>
        )

        const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
        const file = new File(["test-zip-content"], "oversized-bundle.zip", {
            type: "application/zip",
        })
        fireEvent.change(fileInput, { target: { files: [file] } })

        await userEvent.click(screen.getByRole("button", { name: /^import$/i }))
        await userEvent.click(screen.getByRole("button", { name: "Confirm & Import" }))

        await waitFor(() => {
            expect(
                screen.getByText(/Insufficient disk space for collection bundle import/i)
            ).toBeInTheDocument()
        })
        expect(dataImportsApi.create).toHaveBeenCalledWith(1, file.size)
        expect(dataImportsApi.uploadChunk).not.toHaveBeenCalled()

        overlay.remove()
    })
})

describe("ExportBundleDrawer", () => {
    it("loads and displays recent exports on drawer open", async () => {
        const overlay = addOverlayRoot()
        const mockExports: CollectionBundleExport[] = [
            {
                export_id: "export-uuid-1",
                project_id: 1,
                collection_id: 10,
                queue_id: 88,
                status: "completed",
                filename: "collection-10.zip",
                size_b: 1024 * 1024 * 5,
                counts: { media: 10, sites: 2 },
                warnings: null,
                error: null,
                creation_date: "2026-09-20 10:00:00",
                completion_date: "2026-09-20 10:02:00",
                expires_at: "2026-09-21 10:02:00",
            },
        ]
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: mockExports,
        })

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Test Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        expect(screen.getByRole("button", { name: "Export Bundle" })).toBeInTheDocument()
        expect(
            screen.getByText("An offline bundle includes media, sites, annotations, reviews, and labels.")
        ).toBeInTheDocument()
        await waitFor(() => {
            expect(screen.getByText("collection-10.zip")).toBeInTheDocument()
        })
        expect(screen.getByText("Sites: 2 · Media: 10")).toBeInTheDocument()
        expect(screen.getByRole("button", { name: /download/i })).toBeInTheDocument()
        expect(collectionBundleExportsApi.list).toHaveBeenCalledWith(1, 10)

        overlay.remove()
    })

    it("resumes polling when there is an active running/queued export", async () => {
        const overlay = addOverlayRoot()
        const runningExport: CollectionBundleExport = {
            export_id: "export-uuid-running",
            project_id: 1,
            collection_id: 10,
            queue_id: 89,
            status: "queued",
            filename: null,
            size_b: null,
            counts: null,
            warnings: null,
            error: null,
            creation_date: "2026-09-20 10:10:00",
            completion_date: null,
            expires_at: null,
        }
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: [runningExport],
        })
        vi.mocked(collectionBundleExportsApi.get).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: {
                ...runningExport,
                status: "completed",
                filename: "completed-bundle.zip",
            },
        })

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Test Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        await waitFor(() => {
            expect(collectionBundleExportsApi.get).toHaveBeenCalledWith(
                "export-uuid-running",
                expect.any(AbortSignal)
            )
        })

        await waitFor(() => {
            expect(screen.getByText("completed-bundle.zip")).toBeInTheDocument()
        })

        overlay.remove()
    })

    it("requests a download ticket and starts native browser download on click", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(collectionBundleExportsApi.createDownloadTicket).mockReset()
        vi.mocked(downloadFileFromUrl).mockReset()

        const mockExport: CollectionBundleExport = {
            export_id: "export-uuid-large",
            project_id: 1,
            collection_id: 10,
            queue_id: 90,
            status: "completed",
            filename: "large-collection-6gb.zip",
            size_b: 6 * 1024 * 1024 * 1024,
            counts: { media: 200, sites: 5 },
            warnings: null,
            error: null,
            creation_date: "2026-09-20 10:00:00",
            completion_date: "2026-09-20 10:15:00",
            expires_at: "2026-09-21 10:15:00",
        }
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: [mockExport],
        })
        vi.mocked(collectionBundleExportsApi.createDownloadTicket).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: {
                ticket: "short-lived-ticket-123",
                expires_in_seconds: 600,
                expires_at: "2026-09-20 10:25:00",
            },
        })

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Large Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        const downloadButton = await screen.findByRole("button", { name: /download/i })
        await userEvent.click(downloadButton)

        await waitFor(() => {
            expect(collectionBundleExportsApi.createDownloadTicket).toHaveBeenCalledWith(
                "export-uuid-large"
            )
            expect(downloadFileFromUrl).toHaveBeenCalledWith(
                "/api/v1/collection-bundle-exports/export-uuid-large/file?ticket=short-lived-ticket-123",
                "large-collection-6gb.zip"
            )
        })

        overlay.remove()
    })

    it("does not trigger native download when ticket creation fails", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(collectionBundleExportsApi.createDownloadTicket).mockReset()
        vi.mocked(downloadFileFromUrl).mockReset()

        const mockExport: CollectionBundleExport = {
            export_id: "export-uuid-fail",
            project_id: 1,
            collection_id: 10,
            queue_id: 91,
            status: "completed",
            filename: "expired-bundle.zip",
            size_b: 1024,
            counts: { media: 1 },
            warnings: null,
            error: null,
            creation_date: "2026-09-20 10:00:00",
            completion_date: "2026-09-20 10:01:00",
            expires_at: "2026-09-21 10:01:00",
        }
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: [mockExport],
        })
        vi.mocked(collectionBundleExportsApi.createDownloadTicket).mockRejectedValueOnce(
            new Error("Collection bundle export has expired")
        )

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Expired Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        const downloadButton = await screen.findByRole("button", { name: /download/i })
        await userEvent.click(downloadButton)

        await waitFor(() => {
            expect(collectionBundleExportsApi.createDownloadTicket).toHaveBeenCalledWith(
                "export-uuid-fail"
            )
        })
        expect(downloadFileFromUrl).not.toHaveBeenCalled()

        overlay.remove()
    })

    it("surfaces insufficient storage error when export creation is rejected", async () => {
        const overlay = addOverlayRoot()
        vi.mocked(collectionBundleExportsApi.list).mockResolvedValueOnce({
            code: 200,
            message: "Success",
            data: [],
        })
        vi.mocked(collectionBundleExportsApi.create).mockRejectedValueOnce(
            new Error("Insufficient disk space for collection bundle export: requires 20.4 GB, only 8.00 GB available.")
        )

        render(
            <MemoryRouter>
                <ExportBundleDrawer
                    open
                    projectId={1}
                    collection={{ collection_id: 10, name: "Large Collection" }}
                    onClose={vi.fn()}
                />
            </MemoryRouter>
        )

        const createButton = await screen.findByRole("button", { name: /export bundle/i })
        await userEvent.click(createButton)

        await waitFor(() => {
            expect(
                screen.getByText(/Insufficient disk space for collection bundle export/i)
            ).toBeInTheDocument()
        })

        overlay.remove()
    })
})

describe("formatBundleCounts", () => {
    it("formats bundle counts with media breakdown and plural audios/photos", () => {
        const counts = {
            sites: 1,
            media: 7,
            audio: 4,
            photos: 3,
            media_files: 7,
            annotations: 201,
            reviews: 0,
            labels: 0,
        }
        expect(formatBundleCounts(counts)).toBe(
            "Sites: 1 · Media: 7 (4 audios, 3 photos) · Annotations: 201 · Reviews: 0 · Labels: 0"
        )
    })

    it("handles singular audio and photo counts", () => {
        const counts = {
            media: 2,
            audio: 1,
            photos: 1,
        }
        expect(formatBundleCounts(counts)).toBe("Media: 2 (1 audio, 1 photo)")
    })

    it("formats counts without audio/photo breakdown", () => {
        const counts = {
            sites: 2,
            media: 10,
        }
        expect(formatBundleCounts(counts)).toBe("Sites: 2 · Media: 10")
    })

    it("returns empty string for null or undefined counts", () => {
        expect(formatBundleCounts(null)).toBe("")
        expect(formatBundleCounts(undefined)).toBe("")
    })
})
