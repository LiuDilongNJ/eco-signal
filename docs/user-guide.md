# ecoSignal User Guide

[中文](user-guide.zh.md) · [Documentation home](../README.md)

**For:** researchers, field workers, uploaders, annotators, and reviewers.  
**Before you begin:** sign in and obtain access to the project and collection you will use. Visible actions depend on your permissions.

## Contents

- [Work in a project](#work-in-a-project)
- [Upload and process media](#upload-and-process-media)
- [Annotate, review, and analyse](#annotate-review-and-analyse)
- [Import tabular data](#import-tabular-data)
- [Use offline collection bundles](#use-offline-collection-bundles)
- [Track background work](#track-background-work)

## Work in a project

Open a project, then select a collection to work with its audio, photos, sites, annotations, reviews, and related records. Use the available list, map, and detail views to filter and inspect records. A missing project, collection, or action normally means it is outside your current access scope.

Use collection-scoped work when recording, uploading, annotating, reviewing, or analysing data. Project and collection managers may expose additional management controls; see the [Administrator Guide](admin-guide.md).

## Change the creator

In **Data → Collections**, select one or more collections and choose **Edit**. Managers can search **Creator** for an active user with access to every selected collection or an active system administrator. The creator is shared across all linked projects. Changing this credit leaves permissions and contributors unchanged.

In **Audios** and **Photos**, **Uploader** is read-only. The original **Creator** remains visible even when unavailable for selection. Leave the field untouched to retain each record’s credit, or clear it to remove the media credit.

## Upload and process media

Select one or more audio or photo files in the upload drawer, wait until their chunks finish uploading, then save the batch.

### Media specifications and upload limits

- **Audio recordings**:
  - **Supported formats**: WAV (uncompressed PCM), FLAC, MP3, and OGG.
  - **Size limit**: Up to **1 GB** per audio file. Files exceeding 1 GB are rejected at selection time to prevent unnecessary network usage.
  - **Duration & best practices**: There is no hard duration limit (e.g. seconds or hours). However, for smooth interactive spectrogram visualization, playback, and annotation in web browsers, it is recommended to keep individual recording segments between **10 minutes and 1 hour** (devices should ideally be set to segment long continuous recordings into 30-minute or 60-minute files). High-sample-rate ultrasonic recordings (e.g. 192 kHz or 384 kHz bat acoustics) should be kept shorter to avoid excessive client-side browser memory consumption during waveform decoding.
- **Photos (camera trap & field images)**:
  - **Supported formats**: JPG, PNG, and TIFF.
  - **Size & resolution limits**: Up to **10 MB** per image file and a maximum resolution of **80 Megapixels (80 MP)**.

### Upload queue and processing

- Chunk upload creates staging records only; it does not create a Queue item for each file.
- Saving creates one `upload` Queue item for the accepted batch. Its `total` is the number of submitted files, and `completed` counts only media created successfully.
- The background job merges files, validates content, detects duplicates, creates media records, and generates previews sequentially.
- Duplicate files complete with a warning. Any failed file completes the batch with an error. Check Queue for the result of every submitted batch.

Do not close your browser to wait for completion: closing the drawer does not cancel a saved batch.

## Annotate, review, and analyse

Open a media record to inspect its preview and metadata. Where permitted, create or edit annotations and use reviews to record verification work. Image viewers can show or hide annotation overlays.

An Annotator can create and maintain only their own annotations. A Reviewer can read annotations and reviews, and create and maintain only their own review. Viewer access is read-only; a Manager can work with all objects on the assigned path. These rights are evaluated using the current project and collection together, so access through another project does not apply here.

In **Data → Reviews**, select one or more reviews and choose **Edit**. Changing **Reviewer** requires full review write access for every selected annotation. Search for a reviewer who can review all of them. Leave the field untouched to keep the original reviewers. If two reviews would belong to the same reviewer on one annotation, the entire change is cancelled.

Analysis actions create background work. Follow their progress in Queue and open the completed media or result records to inspect the output. If an action is unavailable, request the matching collection-scoped permission from a manager.
The same account can be logged in on multiple machines simultaneously. Each login creates an independent session but this may lead to changes overwriting each other.

## Import tabular data

For supported Data lists, choose an import option from the **Add** menu. Audio and Photo use their existing **Metadata** menu labels. Select **Import Instructions** or **Metadata Instructions** before preparing a file to see accepted fields and download a resource-specific CSV template.

Files may be `.csv`, `.txt`, or `.json`. Delimited text accepts comma, tab, semicolon, and pipe separators; a `.txt` file may also contain a JSON object array. CSV and delimited text require a header row.

The first submission validates every row without writing data. Review the browser report, correct failures, then confirm the same file to submit one atomic import. Duplicate rows are skipped; any other failed row prevents the batch from being committed. Select the target project and collection before importing collection-scoped resources.

## Use offline collection bundles

Offline collection bundle export and import are restricted to administrators.

### Export

Open **Data > Collections**, select one collection, and choose **Export Bundle**. The application creates the complete media bundle (including referenced taxa, sensors and devices, users, and sound classifications) in the background and provides a download when ready. The file remains available for 24 hours.

For physical media, export resolves the file from the media's storage collection bucket when known (or across linked collection buckets otherwise). For audio files, it checks the exact database filename first and only falls back to same-stem audio formats when the exact file is absent; if multiple fallback files exist or multiple collection buckets remain ambiguous, export aborts with a conflict error.

### Import

Select the target project, open **Data > Collections**, choose **Import Bundle**, and select one ZIP file. Progress, created and skipped counts, conflicts, and warnings remain available in Queue after the drawer closes.

The target `project_id` must already exist and the importer must be an administrator. Offline import batches accept `.zip` files only. The bundle signature and SHA-256 checksums are verified before data is imported. Bundles must include the referenced lookup files (`taxa.json`, `sensors.json`, `users.json`, and `sound_classifications.json`); bundles exported prior to this format must be re-exported.

Cross-instance reference matching keeps existing target-instance values without overwriting:
- **Taxa**: matched by lowest Catalogue of Life ID (or scientific name for custom taxa); missing entries are created.
- **Devices & sensors**: recorders, microphones, cameras, and lenses are matched by UUID; sensors are matched first by UUID, then by device combination plus serial number (blank matches blank); missing entries are created. Any recorder–microphone or camera–lens combination referenced by imported sensors is also ensured in the `recorder_microphone` / `camera_lens` association tables without overwriting existing associations or notes.
- **Users**: matched uniquely by email; unmatched or ambiguous users fall back to the importing administrator with a summary warning.
- **Sound classifications**: matched by component and type; missing entries are created.
- **Licenses & IUCN GET**: licenses are matched by name and IUCN GET references by ID; missing entries are imported as null with a warning.

Media UUID is the identity key: matching UUID and binary content is reused and linked to the target collection, while matching UUID with different content aborts the import. Equal file hashes with different UUIDs remain separate media records. Existing files are never overwritten, and filename collisions receive a deterministic UUID suffix. Audio and photo previews are regenerated after import; preview-generation problems are reported as warnings without discarding successfully imported media. The export endpoint is `POST /api/v1/collection-bundle-exports`; import sessions use `POST /api/v1/data-imports`.

## Track background work

Use **Queue** to monitor upload, analysis, export, import, and similar background work. Open a row for its status and result counts. A warning means work completed with non-blocking findings; an error means at least one required operation failed. Share the Queue item details with a manager when you need help resolving a failure.

## Related documentation

- [Administrator Guide](admin-guide.md) for permissions, imports, and operations
- [README](../README.md) for local setup and tests
- [Documentation home](../README.md)
