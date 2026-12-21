import { describe, expect, it } from "vitest"

import { IMPORT_RESOURCE_CONFIGS } from "./importConfigs"

function parseCsvRecord(record: string): string[] {
    const values: string[] = []
    let value = ""
    let quoted = false

    for (let index = 0; index < record.length; index += 1) {
        const character = record[index]
        if (character === '"') {
            if (quoted && record[index + 1] === '"') {
                value += character
                index += 1
            } else {
                quoted = !quoted
            }
        } else if (character === "," && !quoted) {
            values.push(value)
            value = ""
        } else {
            value += character
        }
    }

    values.push(value)
    return values
}

describe("import resource templates", () => {
    it("keeps every template aligned with its accepted field list", () => {
        Object.values(IMPORT_RESOURCE_CONFIGS).forEach((config) => {
            const [header, example, additionalExample] = config.template.trimEnd().split("\n")
            expect(header).toBe(config.fields.map((field) => field.name).join(","))
            expect(example).toBeTruthy()
            expect(parseCsvRecord(example!)).toHaveLength(config.fields.length)
            expect(additionalExample).toBeTruthy()
            expect(parseCsvRecord(additionalExample!)).toHaveLength(config.fields.length)
            expect(config.template.trimEnd().split("\n")).toHaveLength(3)
            expect(config.templateFileName).toMatch(/_template\.csv$/)
        })
    })

    it("uses matching media and annotation assignments in task CSV and JSON templates", () => {
        const tasks = IMPORT_RESOURCE_CONFIGS.tasks
        const [header, ...records] = tasks.template.trimEnd().split("\n")
        expect(header).toBe("media_id,type,annotation_id,assigner_id,assignee_id,comment")
        expect(tasks.example).toMatchObject({ type: "media", annotation_id: null, assigner_id: null })
        expect(tasks.additionalExample).toMatchObject({ type: "annotation", annotation_id: 201, assigner_id: 5 })
        expect(records.map(parseCsvRecord)).toEqual(
            [tasks.example, tasks.additionalExample].map((row) => Object.values(row).map((v) => String(v ?? ""))),
        )
        expect(tasks.instructionsIntro).toContain("Tasks CSV export")
        expect(tasks.fields.find((field) => field.name === "assigner_id")?.description).toContain("Only system administrators")
    })

    it("restores the audio and photo metadata templates", () => {
        expect(IMPORT_RESOURCE_CONFIGS.audioMetadata.templateFileName).toBe("audio_metadata_template.csv")
        expect(IMPORT_RESOURCE_CONFIGS.photoMetadata.templateFileName).toBe("photo_metadata_template.csv")
        expect(IMPORT_RESOURCE_CONFIGS.audioMetadata.template).toContain("sampling_rate_hz")
        expect(IMPORT_RESOURCE_CONFIGS.photoMetadata.template).toContain("exposure_ms")
    })

    it("guides metadata imports through one instructions entry", () => {
        for (const key of ["audioMetadata", "photoMetadata"] as const) {
            const config = IMPORT_RESOURCE_CONFIGS[key]
            expect(config.combinedImport).toBe(true)
            expect(config.instructionsIntro).toContain("metadata only")
            expect(config.instructionsIntro).toContain("map or the timeline")
            expect(config.instructionsUploadPrompt).toBe("Select a metadata file to upload to the current collection.")
        }
    })

    it("provides separate, media-specific annotation templates", () => {
        const audio = IMPORT_RESOURCE_CONFIGS.audioAnnotations
        const photo = IMPORT_RESOURCE_CONFIGS.photoAnnotations

        expect(audio.templateFileName).toBe("audio_annotations_template.csv")
        expect(audio.fields.map((field) => field.name)).toContain("sound_id")
        expect(audio.fields.map((field) => field.name)).not.toContain("object_type")
        expect(audio.fields.find((field) => field.name === "min_x")?.description).toContain("seconds")

        expect(photo.templateFileName).toBe("photo_annotations_template.csv")
        expect(photo.fields.map((field) => field.name)).toContain("object_type")
        expect(photo.fields.map((field) => field.name)).not.toContain("sound_id")
        expect(photo.fields.find((field) => field.name === "min_x")?.description).toContain("pixels")
    })

    it("excludes scoped and generated fields while retaining the user password input", () => {
        const forbidden = ["project_id", "collection_id", "media_type", "uuid", "creation_date", "creator_id", "reviewer_id"]
        Object.values(IMPORT_RESOURCE_CONFIGS).forEach((config) => {
            const fields = config.fields.map((field) => field.name)
            forbidden.forEach((name) => expect(fields).not.toContain(name))
            if (config !== IMPORT_RESOURCE_CONFIGS.tasks) expect(fields).not.toContain("assigner_id")
        })
        expect(IMPORT_RESOURCE_CONFIGS.users.fields.map((field) => field.name)).toContain("password")
    })

    it("uses schema-valid values without environment-specific geography identifiers", () => {
        expect(IMPORT_RESOURCE_CONFIGS.collections.example.sphere).toBe("biosphere")
        expect(IMPORT_RESOURCE_CONFIGS.sites.example.realm_id).toBeNull()
        expect(IMPORT_RESOURCE_CONFIGS.sites.example.biome_id).toBeNull()
        expect(IMPORT_RESOURCE_CONFIGS.sites.example.functional_type_id).toBeNull()
        expect(IMPORT_RESOURCE_CONFIGS.annotations.example.object_type).toBeNull()
        expect(IMPORT_RESOURCE_CONFIGS.annotations.example.taxon_id).toBeNull()
    })

    it("documents where to find every foreign-key identifier", () => {
        Object.values(IMPORT_RESOURCE_CONFIGS).forEach((config) => {
            config.fields
                .filter((item) => /_(id|gid)$/.test(item.name))
                .forEach((item) => {
                    expect(item.reference).toMatch(/^Find in: .*table/)
                    expect(item.reference).not.toContain("Settings →")
                    expect(item.reference).not.toContain("Tables →")
                    expect(item.reference).not.toContain("/api/")
                })
        })

        const byName = (fields: ReadonlyArray<{ name: string; reference?: string }>, name: string) =>
            fields.find((item) => item.name === name)?.reference

        expect(byName(IMPORT_RESOURCE_CONFIGS.audioAnnotations.fields, "media_id")).toBe("Find in: Audios table (ID column)")
        expect(byName(IMPORT_RESOURCE_CONFIGS.audioAnnotations.fields, "sound_id")).toBe("Find in: Sounds table (ID column)")
        expect(byName(IMPORT_RESOURCE_CONFIGS.audioAnnotations.fields, "taxon_id")).toBe("Find in: Taxa table (ID column)")
        expect(byName(IMPORT_RESOURCE_CONFIGS.photoAnnotations.fields, "media_id")).toBe("Find in: Photos table (ID column)")
        expect(byName(IMPORT_RESOURCE_CONFIGS.reviews.fields, "annotation_id")).toBe("Find in: Annotations table (ID column)")
        expect(byName(IMPORT_RESOURCE_CONFIGS.reviews.fields, "annotation_review_status_id")).toBe(
            "Find in: Review Statuses table (1 = Accepted, 2 = Corrected, 3 = Rejected, 4 = Uncertain)",
        )
        expect(byName(IMPORT_RESOURCE_CONFIGS.tasks.fields, "assignee_id")).toBe("Find in: Users table (ID column)")
        expect(byName(IMPORT_RESOURCE_CONFIGS.indexLogs.fields, "index_id")).toBe("Find in: Index Types table (index_id column)")
        expect(byName(IMPORT_RESOURCE_CONFIGS.sites.fields, "iho_id")).toBe("Find in: IHO Sea Areas table (id column)")
        expect(byName(IMPORT_RESOURCE_CONFIGS.sites.fields, "gadm0_gid")).toBe("Find in: GADM Level 0 table (GID_0 column)")
    })
})
