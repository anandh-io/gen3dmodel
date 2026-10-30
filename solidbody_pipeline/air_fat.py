"""Air-cavity mask generation for the Air/Fat pipeline stage."""

import numpy as np
from scipy import ndimage as ndi

def create_air_mask(
    ct,
    solid_body_mask,
    occupied_mask,
    trachea_air_mask,
    ijk_to_ras,
    spacing_xyz,
    max_hu,
    padding_mm,
    opening_close_mm,
    length_from_top_mm,
):
    """Build the CT-derived Air cavity and combine it with the trachea label."""
    radius_mm = max(0.0, float(padding_mm))
    spacing_kji = (spacing_xyz[2], spacing_xyz[1], spacing_xyz[0])
    extent = tuple(
        int(np.ceil(radius_mm / axis_spacing)) for axis_spacing in spacing_kji
    )
    kk, jj, ii = np.ogrid[
        -extent[0]:extent[0] + 1,
        -extent[1]:extent[1] + 1,
        -extent[2]:extent[2] + 1,
    ]
    air_kernel = (
        (kk * spacing_kji[0]) ** 2
        + (jj * spacing_kji[1]) ** 2
        + (ii * spacing_kji[2]) ** 2
        <= radius_mm ** 2
    )

    close_radius = max(0.0, float(opening_close_mm))
    extent_j = int(np.ceil(close_radius / spacing_xyz[1]))
    extent_i = int(np.ceil(close_radius / spacing_xyz[0]))
    close_j, close_i = np.ogrid[
        -extent_j:extent_j + 1,
        -extent_i:extent_i + 1,
    ]
    closing_kernel = (
        (close_j * spacing_xyz[1]) ** 2
        + (close_i * spacing_xyz[0]) ** 2
        <= close_radius ** 2
    )
    air_envelope = np.stack(
        [
            ndi.binary_fill_holes(
                ndi.binary_closing(slice_mask, structure=closing_kernel)
            )
            for slice_mask in solid_body_mask
        ],
        axis=0,
    )
    safe_body_interior = ndi.binary_erosion(air_envelope, structure=air_kernel)
    low_hu_air = ct.astype(np.float32, copy=False) <= max_hu
    air_mask = safe_body_interior & ~occupied_mask & low_hu_air

    i_grid = np.arange(ct.shape[2], dtype=np.float32)[None, :]
    j_grid = np.arange(ct.shape[1], dtype=np.float32)[:, None]
    body_superior_z = -np.inf
    for slice_index in range(solid_body_mask.shape[0]):
        body_j, body_i = np.nonzero(solid_body_mask[slice_index])
        if body_i.size:
            body_z = (
                ijk_to_ras.GetElement(2, 0) * body_i
                + ijk_to_ras.GetElement(2, 1) * body_j
                + ijk_to_ras.GetElement(2, 2) * slice_index
                + ijk_to_ras.GetElement(2, 3)
            )
            body_superior_z = max(body_superior_z, float(body_z.max()))
    inferior_cutoff_z = body_superior_z - float(length_from_top_mm)
    for slice_index in range(ct.shape[0]):
        slice_z = (
            ijk_to_ras.GetElement(2, 0) * i_grid
            + ijk_to_ras.GetElement(2, 1) * j_grid
            + ijk_to_ras.GetElement(2, 2) * slice_index
            + ijk_to_ras.GetElement(2, 3)
        )
        air_mask[slice_index] &= slice_z >= inferior_cutoff_z

    # The nasal and oral cavities can be disconnected from the trachea in the
    # thresholded mask (especially where mucosa or partial-volume voxels exceed
    # max_hu). Keep every candidate cavity and the TotalSegmentator trachea;
    # retaining only the largest island drops the small but valid upper-airway
    # regions in some patients.
    air_mask |= trachea_air_mask
    _, island_count = ndi.label(air_mask)
    return air_mask, island_count


def create_fat_mask(solid_body_mask, occupied_mask):
    """Assign the unoccupied part of the solid body envelope to Fat."""
    return solid_body_mask & ~occupied_mask
