import { describe, expect, it } from "vitest"

import {
    buildCollectionLinkTree,
    buildLinkPatchDelta,
    cascadeCollectionChoices,
    choicesFromBatchOptionIds,
    cycleLinkChoice,
    initialLinkChoice,
    projectChoiceFromCollections,
} from "./linkSiteSelection"

describe("link site selection", () => {
    it("marks a collection as partial only when some selected sites are linked", () => {
        expect(initialLinkChoice(0, 2)).toBe("none")
        expect(initialLinkChoice(2, 2)).toBe("all")
        expect(initialLinkChoice(1, 2)).toBe("keep")
        expect(initialLinkChoice(1, 1)).toBe("all")
    })

    it("cycles a partial link through assign all, unlink all, then leave unchanged", () => {
        expect(cycleLinkChoice("keep", "keep")).toBe("all")
        expect(cycleLinkChoice("all", "keep")).toBe("none")
        expect(cycleLinkChoice("none", "keep")).toBe("keep")
    })

    it("toggles a fully linked or unlinked collection between all and none", () => {
        expect(cycleLinkChoice("all", "all")).toBe("none")
        expect(cycleLinkChoice("none", "all")).toBe("all")
        expect(cycleLinkChoice("none", "none")).toBe("all")
        expect(cycleLinkChoice("all", "none")).toBe("none")
    })

    it("builds tri-state maps from batch selected and partial option IDs", () => {
        expect(choicesFromBatchOptionIds([10, 11, 12], [10], [11])).toEqual({
            10: "all",
            11: "keep",
            12: "none",
        })
    })

    it("computes incremental add/remove deltas and ignores untouched partial items", () => {
        const initial = { 10: "all" as const, 11: "keep" as const, 12: "none" as const, 13: "all" as const }
        expect(
            buildLinkPatchDelta(initial, { 10: "all", 11: "keep", 12: "none", 13: "all" }, [10, 11, 12, 13]),
        ).toEqual({ addIds: [], removeIds: [] })

        expect(
            buildLinkPatchDelta(initial, { 10: "all", 11: "all", 12: "all", 13: "none" }, [10, 11, 12, 13]),
        ).toEqual({ addIds: [11, 12], removeIds: [13] })

        expect(
            buildLinkPatchDelta(initial, { 10: "all", 11: "none", 12: "none", 13: "all" }, [10, 11, 12, 13]),
        ).toEqual({ addIds: [], removeIds: [11] })
    })

    it("normalizes grouped project/collection tree and selected/partial IDs", () => {
        const parsed = buildCollectionLinkTree({
            current_project: {
                project_id: 7,
                project_name: "Wetlands",
                collections: [
                    { collection_id: 10, name: "Wetland", selected: true },
                    { collection_id: 11, name: "Forest", partial: true },
                ],
            },
            selected_project_ids: [7],
            partial_project_ids: [9],
        })
        expect(parsed.treeData).toEqual([
            {
                id: 7,
                name: "Wetlands",
                isCurrent: true,
                collections: [
                    { id: 10, name: "Wetland" },
                    { id: 11, name: "Forest" },
                ],
            },
        ])
        expect(parsed.selectedCollectionIds).toEqual([10])
        expect(parsed.partialCollectionIds).toEqual([11])
        expect(parsed.selectedProjectIds).toEqual([7])
        expect(parsed.partialProjectIds).toEqual([9])
    })

    it("restores collection choices when a partial project returns to unchanged", () => {
        expect(cascadeCollectionChoices("all", [10, 11], { 10: "all", 11: "keep" })).toEqual({
            10: "all",
            11: "all",
        })
        expect(cascadeCollectionChoices("none", [10, 11], { 10: "all", 11: "keep" })).toEqual({
            10: "none",
            11: "none",
        })
        expect(cascadeCollectionChoices("keep", [10, 11], { 10: "all", 11: "keep" })).toEqual({
            10: "all",
            11: "keep",
        })
    })

    it("keeps a partial project unchanged when only some collections are explicit", () => {
        expect(projectChoiceFromCollections(["all", "keep"], "keep", "all")).toBe("keep")
        expect(projectChoiceFromCollections(["all", "all"], "keep", "all")).toBe("all")
        expect(projectChoiceFromCollections(["all", "all", "none"], "all", "all")).toBe("all")
        expect(projectChoiceFromCollections(["none", "keep"], "all", "none")).toBe("none")
    })

    it("restores a partial parent project when children return to their initial choices", () => {
        expect(
            projectChoiceFromCollections(["keep"], "none", "keep", "keep", ["keep"]),
        ).toBe("keep")
        expect(
            projectChoiceFromCollections(["all", "keep"], "none", "keep", "keep", ["all", "keep"]),
        ).toBe("keep")
    })
})
