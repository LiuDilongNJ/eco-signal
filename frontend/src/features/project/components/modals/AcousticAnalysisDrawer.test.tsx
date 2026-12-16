import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest"

import { AcousticAnalysisDrawer } from "./AcousticAnalysisDrawer"
import { annotationCreatorTypeBadgeLabel } from "../media/media-detail/mediaDetailSupport"

const { runAcousticIndices, messageSuccess, messageWarning, messageError } = vi.hoisted(() => ({
    runAcousticIndices: vi.fn(),
    messageSuccess: vi.fn(),
    messageWarning: vi.fn(),
    messageError: vi.fn(),
}))

vi.mock("../../../../api/endpoints/analysis", () => ({
    analysisApi: { runAcousticIndices },
}))

vi.mock("@/store/useAppStore", () => ({
    useAppStore: (selector: (state: { effectiveTheme: "light" | "dark" }) => unknown) =>
        selector({ effectiveTheme: "light" }),
}))

vi.mock("../../hooks/useAntdBrandConfig", () => ({
    useAntdBrandConfig: () => ({}),
}))

vi.mock("@/components/ui", async (importOriginal) => {
    const actual = await importOriginal<typeof import("@/components/ui")>()
    return {
        ...actual,
        FormDrawer: ({
            open,
            title,
            footer,
            children,
        }: {
            open: boolean
            title: ReactNode
            footer: ReactNode
            children: ReactNode
        }) =>
            open ? (
                <div role="dialog">
                    <div>{title}</div>
                    <div>{children}</div>
                    <div>{footer}</div>
                </div>
            ) : null,
        CustomScrollArea: ({ children }: { children: ReactNode }) => <div>{children}</div>,
        message: {
            ...actual.message,
            success: messageSuccess,
            warning: messageWarning,
            error: messageError,
        },
    }
})

beforeAll(() => {
    class ResizeObserverMock {
        disconnect() {}
        observe() {}
        unobserve() {}
    }

    vi.stubGlobal("ResizeObserver", ResizeObserverMock)
    Object.defineProperty(window, "matchMedia", {
        configurable: true,
        value: vi.fn().mockImplementation(() => ({
            matches: false,
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
        })),
    })
})

beforeEach(() => {
    vi.clearAllMocks()
})

describe("AcousticAnalysisDrawer", () => {
    it("renders single-item title and disables Player-only options", () => {
        render(
            <AcousticAnalysisDrawer
                open={true}
                mediaIds={[10]}
                projectId={5}
                onClose={vi.fn()}
            />,
        )

        expect(screen.getByText("Acoustic Analysis")).toBeInTheDocument()
        expect(screen.getByRole("radio", { name: "Template Matching" })).toBeDisabled()
        expect(screen.getByRole("radio", { name: "Frequency of Maximum Energy" })).toBeDisabled()
        expect(screen.getAllByText("Player only")).toHaveLength(2)

        const roiRadio = screen.getByRole("radio", { name: "ROI Detector" })
        expect(roiRadio).toBeChecked()
        expect(roiRadio).toBeEnabled()
    })

    it("renders batch title, clamps default max_freq by Nyquist hint, and submits batch job", async () => {
        const onClose = vi.fn()
        const onSuccess = vi.fn()
        runAcousticIndices.mockResolvedValue({
            code: 200,
            message: "success",
            data: { queued: [{ queue_id: 12 }], failed: [] },
        })

        render(
            <AcousticAnalysisDrawer
                open={true}
                mediaIds={[10, 11]}
                projectId={5}
                maxFrequencyHint={4000}
                onClose={onClose}
                onSuccess={onSuccess}
            />,
        )

        expect(screen.getByText("Acoustic Analysis for 2 Items")).toBeInTheDocument()
        expect(
            screen.getByText("Find region of interest using known estimates of signal length and frequency limits."),
        ).toBeInTheDocument()
        expect(screen.getByLabelText("ROI flims max (Hz)")).toHaveValue("3999")
        expect(screen.getByLabelText("ROI flims min (Hz)")).toHaveValue("1000")

        fireEvent.click(screen.getByRole("button", { name: "Run" }))
        await waitFor(() => expect(runAcousticIndices).toHaveBeenCalled())

        expect(runAcousticIndices).toHaveBeenCalledWith({
            project_id: 5,
            media_ids: [10, 11],
            indices: [
                {
                    analysis_type: "roi_detector",
                    params: {
                        min_freq: 1000,
                        max_freq: 3999,
                        tlen: 2,
                        th: 0,
                    },
                },
            ],
        })
        expect(messageSuccess).toHaveBeenCalled()
        expect(onSuccess).toHaveBeenCalled()
        expect(onClose).toHaveBeenCalled()
    })

    it("warns when some recordings in a batch fail Nyquist validation", async () => {
        const onClose = vi.fn()
        const onSuccess = vi.fn()
        runAcousticIndices.mockResolvedValue({
            code: 200,
            message: "success",
            data: {
                queued: [{ queue_id: 12 }],
                failed: [{ media_id: 11, reason: "Minimum frequency exceeds Nyquist" }],
            },
        })

        render(
            <AcousticAnalysisDrawer
                open={true}
                mediaIds={[10, 11]}
                projectId={5}
                onClose={onClose}
                onSuccess={onSuccess}
            />,
        )

        fireEvent.click(screen.getByRole("button", { name: "Run" }))
        await waitFor(() => expect(messageWarning).toHaveBeenCalled())
        expect(onSuccess).toHaveBeenCalled()
        expect(onClose).toHaveBeenCalled()
    })

    it("formats roi_detector creator badge label", () => {
        expect(annotationCreatorTypeBadgeLabel("roi_detector")).toBe("ROI Detector")
        expect(annotationCreatorTypeBadgeLabel("roi-detector")).toBe("ROI Detector")
    })
})
