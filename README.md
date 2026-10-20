## About

DICOM [Parametric Map](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_A.75.html) (SOP class `1.2.840.10008.5.1.4.1.1.30`) test images for dcm2niix [issue 1041](https://github.com/rordenlab/dcm2niix/issues/1041). Multi-channel maps share slice positions; channels differ only by each frame's `RealWorldValueMappingSequence` `LUTLabel` (0040,9210). dcm2niix should save one volume per channel, named with the `LUTLabel` suffix.

`In/` was written by `gen_pm.py` (pydicom 3, highdicom 0.28.1), adapted from the script in the issue. Each voxel holds its channel value plus its slice index, so mixed channels or misordered slices show in the output.

- `pm_3ch` — 3 slices × 3 channels (`T2STAR`, `UT2STAR`, `S0`), dimension index on position only, as reported.
- `pm_3ch_lutdim` — as `pm_3ch` with an added `LUTLabel` dimension index (the reporter's variant).
- `pm_1ch` — single channel control; no suffix.
- `pm_3ch_perframeiop` — orientation per frame instead of shared, vendor unknown (dimension-index record path, not the Hitachi fallback).
- `pm_3ch_tworwvm` — two mappings per frame; only the first defines the channel.
- `pm_3ch_implicit` — Implicit VR Little Endian.
- `pm_3ch_temporal` — 2 time points (+100) × 3 channels, `TemporalPositionIndex` in the dimension index; one 4D file per channel.
- `pm_3ch_stack` — `StackID`/`InStackPositionNumber` in the dimension index (Part 17 example style); stack position must not be split twice.

`Ref/` reports `"Manufacturer": "Hitachi"` (`pm_3ch_perframeiop` and `pm_3ch_implicit` report none; implicit VR does not descend into that sequence): the top-level vendor `test` is unrecognized, so dcm2niix falls back to highdicom's nested `ContributingEquipmentSequence` Manufacturer "Highdicom…", whose `HI` prefix matches Hitachi. This is a known mis-detection, not part of the Parametric Map fix.

UIDs are random, so rerunning `gen_pm.py` changes `In/` and requires regenerating `Ref/`.

## Running

Run `batch.sh`. It converts `In/` → `Out/` and diffs against `Ref/`. Requires dcm2niix with the issue 1041 fix.
