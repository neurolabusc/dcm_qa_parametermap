#!/usr/bin/env python3
"""Write Parametric Map test DICOMs to In/ (dcm2niix issue 1041).

Requires pydicom 3 and highdicom 0.28.1. UIDs are random, so outputs are
not byte-reproducible: regenerating In/ also requires regenerating Ref/.
"""
import copy
import os
import numpy as np
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import ExplicitVRLittleEndian, ImplicitVRLittleEndian, MRImageStorage, generate_uid
from highdicom.pm import ParametricMap, RealWorldValueMapping
from highdicom.sr import CodedConcept

CHANNELS = [("T2STAR", "ms", 80.0), ("UT2STAR", "ms", 5.0), ("S0", "1", 1000.0)]
NSLICE = 3

study, series, frame = generate_uid(), generate_uid(), generate_uid()
sources = []
for k in range(NSLICE):
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds.SOPClassUID, ds.SOPInstanceUID = MRImageStorage, generate_uid()
    ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.FrameOfReferenceUID = study, series, frame
    ds.Modality, ds.PatientID, ds.PatientName, ds.PatientSex = "MR", "1", "Test^Patient", "O"
    ds.PatientBirthDate = ds.AccessionNumber = ds.ReferringPhysicianName = ""
    ds.StudyDate, ds.StudyTime = "20260101", "120000"
    ds.StudyID, ds.SeriesNumber, ds.InstanceNumber = "1", 1, k + 1
    ds.ImagePositionPatient, ds.ImageOrientationPatient = [0, 0, 3 * k], [1, 0, 0, 0, 1, 0]
    ds.PixelSpacing, ds.SliceThickness = [1, 1], 3
    ds.Rows = ds.Columns = 4
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 0
    ds.PixelData = np.zeros((4, 4), np.uint16).tobytes()
    sources.append(ds)


def mapping(label, unit, hi):
    return RealWorldValueMapping(lut_label=label, lut_explanation=label,
                                 unit=CodedConcept(unit, "UCUM", unit),
                                 value_range=(0.0, hi), slope=1.0, intercept=0.0)


def write(name, series_number, channels, lut_dim=False, perframe_iop=False, two_rwvm=False, implicit=False, temporal=False, stack=False):
    # voxel = channel value + slice index, so channel mixing and slice order both show in the output
    values = np.stack([np.stack([np.full((4, 4), v + k, np.float32) for k in range(NSLICE)])
                       for _, _, v in channels], axis=-1)
    mappings = [[mapping(lbl, u, 2 * v + NSLICE)] for lbl, u, v in channels]
    if len(channels) == 1:  # highdicom wants a 3D array with a flat mapping list
        values, mappings = values[..., 0], mappings[0]
    pm = ParametricMap(
        source_images=sources, pixel_array=values,
        real_world_value_mappings=mappings,
        series_instance_uid=generate_uid(), series_number=series_number, sop_instance_uid=generate_uid(),
        instance_number=1, manufacturer="test", manufacturer_model_name="test", software_versions="1",
        device_serial_number="1", contains_recognizable_visual_features=False,
        window_center=500.0, window_width=1000.0)
    pm.Laterality = ""  # Type 2C in General Series; highdicom omits it
    pm.ProtocolName = name
    if lut_dim:  # index channels by LUTLabel as well as position
        item = Dataset()
        item.DimensionIndexPointer = 0x00409210
        item.FunctionalGroupPointer = 0x00409096
        pm.DimensionIndexSequence.append(item)
        labels = [c[0] for c in channels]
        for f in pm.PerFrameFunctionalGroupsSequence:
            ch = labels.index(f.RealWorldValueMappingSequence[0].LUTLabel) + 1
            f.FrameContentSequence[0].DimensionIndexValues = [int(f.FrameContentSequence[0].DimensionIndexValues), ch]
    if perframe_iop:  # orientation per frame (follows position in each item); Acme keeps the vendor unknown, not Hitachi
        shared = pm.SharedFunctionalGroupsSequence[0]
        for f in pm.PerFrameFunctionalGroupsSequence:
            f.PlaneOrientationSequence = copy.deepcopy(shared.PlaneOrientationSequence)
        del shared.PlaneOrientationSequence
        pm.ContributingEquipmentSequence[0].Manufacturer = "Acme"
    if two_rwvm:  # a second mapping per frame must not count as another channel
        for f in pm.PerFrameFunctionalGroupsSequence:
            alt = copy.deepcopy(f.RealWorldValueMappingSequence[0])
            alt.LUTLabel = alt.LUTLabel + "_U"
            f.RealWorldValueMappingSequence.append(alt)
    if temporal:  # second time point (+100) indexed by TemporalPositionIndex
        frames, px = list(pm.PerFrameFunctionalGroupsSequence), pm.pixel_array
        new = []
        for t in (1, 2):
            for f in frames:
                g = copy.deepcopy(f)
                fc = g.FrameContentSequence[0]
                fc.TemporalPositionIndex = t
                fc.DimensionIndexValues = [int(fc.DimensionIndexValues), t]
                new.append(g)
        item = Dataset()
        item.DimensionIndexPointer = 0x00209128
        item.FunctionalGroupPointer = 0x00209111
        pm.DimensionIndexSequence.append(item)
        pm.PerFrameFunctionalGroupsSequence = Sequence(new)
        pm.NumberOfFrames = len(new)
        pm.FloatPixelData = np.concatenate([px, px + 100]).astype(np.float32).tobytes()
    if stack:  # StackID/InStackPositionNumber as in the DICOM Part 17 Parametric Map example
        for p in (0x00209056, 0x00209057):
            item = Dataset()
            item.DimensionIndexPointer = p
            item.FunctionalGroupPointer = 0x00209111
            pm.DimensionIndexSequence.append(item)
        for f in pm.PerFrameFunctionalGroupsSequence:
            fc = f.FrameContentSequence[0]
            k = int(fc.DimensionIndexValues)
            fc.StackID = "1"
            fc.InStackPositionNumber = k
            fc.DimensionIndexValues = [k, 1, k]
    if implicit:  # implicit VR: dcm2niix must recognize the nested sequences without VR codes
        pm.file_meta.TransferSyntaxUID = ImplicitVRLittleEndian
    pm.save_as(os.path.join("In", name + ".dcm"), enforce_file_format=True)


if __name__ == "__main__":
    os.makedirs("In", exist_ok=True)
    write("pm_3ch", 2, CHANNELS)
    write("pm_3ch_lutdim", 3, CHANNELS, lut_dim=True)
    write("pm_1ch", 4, CHANNELS[:1])
    write("pm_3ch_perframeiop", 5, CHANNELS, perframe_iop=True)
    write("pm_3ch_tworwvm", 6, CHANNELS, two_rwvm=True)
    write("pm_3ch_implicit", 7, CHANNELS, implicit=True)
    write("pm_3ch_temporal", 8, CHANNELS, temporal=True)
    write("pm_3ch_stack", 9, CHANNELS, stack=True)
