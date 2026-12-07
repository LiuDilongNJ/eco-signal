import { describe, expect, it } from "vitest"

import {
    cascadeCollectionChoices,
    cycleLinkChoice,
    groupSiteLinkUpdates,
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

    it("leaves an untouched partial collection out of the shared update", () => {
        const groups = groupSiteLinkUpdates(
            [
                { siteId: 1, collectionIds: [10, 11], projectIds: [7] },
                { siteId: 2, collectionIds: [10], projectIds: [7] },
            ],
            { 10: "all", 11: "keep", 12: "none" },
            { 7: "all" },
            [10, 11, 12],
            [7],
        )

        expect(groups).toEqual([
            { siteIds: [1], collectionIds: [10, 11], projectIds: [7] },
            { siteIds: [2], collectionIds: [10], projectIds: [7] },
        ])
    })

    it("assigns or removes a clicked partial collection for every selected site", () => {
        const sites = [
            { siteId: 1, collectionIds: [10, 11], projectIds: [7] },
            { siteId: 2, collectionIds: [10], projectIds: [7] },
        ]

        expect(
            groupSiteLinkUpdates(sites, { 10: "all", 11: "all", 12: "none" }, { 7: "all" }, [10, 11, 12], [7]),
        ).toEqual([{ siteIds: [1, 2], collectionIds: [10, 11], projectIds: [7] }])

        expect(
            groupSiteLinkUpdates(sites, { 10: "all", 11: "none", 12: "none" }, { 7: "all" }, [10, 11, 12], [7]),
        ).toEqual([{ siteIds: [1, 2], collectionIds: [10], projectIds: [7] }])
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
})