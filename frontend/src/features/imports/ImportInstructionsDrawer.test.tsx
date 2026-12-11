import { fireEvent, render, screen } from "@testing-library/react"
import type { ReactNode } from "react"
import { beforeAll, describe, expect, it, vi } from "vitest"
import { Checkbox } from "@/components/ui"

vi.mock("@/store/useAppStore", () => ({
    useAppStore: (selector: (state: { effectiveTheme: string }) => unknown) => selector({ effectiveTheme: "light" }),
}))

vi.mock("@/components/ui", async (importOriginal) => {
    const actual = await importOriginal<typeof import("@/components/ui")>()
    const TestDrawer = ({
        open,
        title,
        extra,
        children,
    }: {
        open: boolean
        title: ReactNode
        extra?: ReactNode
        children: ReactNode
    }) => (open ? <section role="dialog">{title}{extra}{children}</section> : null)

    return {
        ...actual,
        CustomScrollArea: ({ children }: { children: ReactNode }) => <div>{children}</div>,
        DetailDrawer: TestDrawer,
    }
})

import { IMPORT_RESOURCE_CONFIGS } from "./importConfigs"
import { ImportInstructionsDrawer } from "./ImportInstructionsDrawer"

beforeAll(() => {
    Object.defineProperty(window, "matchMedia", {
        writable: true,
        value: vi.fn().mockImplementation(() => ({
            matches: false,
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
        })),
    })
})

describe("ImportInstructionsDrawer", () => {
    it("renders reference hints for audio annotation foreign keys", () => {
        render(
            <ImportInstructionsDrawer
                config={IMPORT_RESOURCE_CONFIGS.audioAnnotations}
                open
                onClose={vi.fn()}
            />,
        )

        expect(screen.getByText("Data Import Instructions")).toBeInTheDocument()
        expect(screen.getByText("Find in: Audios table (ID column)")).toBeInTheDocument()
        expect(screen.getByText("Find in: Sounds table (ID column)")).toBeInTheDocument()
        expect(screen.getByText("Find in: Taxa table (ID column)")).toBeInTheDocument()
    })

    it("renders explicit status value mappings for reviews", () => {
        render(
            <ImportInstructionsDrawer
                config={IMPORT_RESOURCE_CONFIGS.reviews}
                open
                onClose={vi.fn()}
            />,
        )

        expect(
            screen.getByText("Find in: Review Statuses table (1 = Accepted, 2 = Corrected, 3 = Rejected, 4 = Uncertain)"),
        ).toBeInTheDocument()
    })

    it("omits reference lines when a resource has no foreign keys", () => {
        const { container } = render(
            <ImportInstructionsDrawer
                config={IMPORT_RESOURCE_CONFIGS.projects}
                open
                onClose={vi.fn()}
            />,
        )

        expect(container.querySelectorAll(".sound-settings-instructions__reference")).toHaveLength(0)
    })

    it("renders optional import options when provided", () => {
        const onToggle = vi.fn()
        render(
            <ImportInstructionsDrawer
                config={IMPORT_RESOURCE_CONFIGS.taxons}
                open
                onClose={vi.fn()}
                extraOptions={
                    <Checkbox onChange={(event) => onToggle(event.target.checked)}>
                        Skip COL validation
                    </Checkbox>
                }
            />,
        )

        const checkbox = screen.getByRole("checkbox", { name: "Skip COL validation" })
        expect(checkbox).toBeInTheDocument()
        fireEvent.click(checkbox)
        expect(onToggle).toHaveBeenCalledWith(true)
        expect(screen.getByText(/optional, max 200 characters/i)).toBeInTheDocument()
    })
})
