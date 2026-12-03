"""Air-cavity mask generation for the Air/Fat pipeline stage."""

import numpy as np
from scipy import ndimage as ndi


def remove_small_air_islands(air_mask, minimum_voxels):
    """Keep Air components >= minimum size, with Slicer's face connectivity."""
    if not isinstance(minimum_voxels, (int, np.integer)) or minimum_voxels < 0:
        raise ValueError("Air minimum island size must be a nonnegative integer.")
    if minimum_voxels <= 1:
        return air_mask, 0, 0
    labels, _ = ndi.label(air_mask, structure=ndi.generate_binary_structure(3, 1))
    sizes = np.bincount(labels.ravel())
    keep = sizes >= minimum_voxels
    keep[0] = False
    small = (sizes[1:] > 0) & (sizes[1:] < minimum_voxels)
    return keep[labels], int(np.count_nonzero(small)), int(sizes[1:][small].sum())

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

    # Combine the height-limited CT candidates with the TotalSegmentator
    # trachea, then retain only components connected to that airway. This
    # removes isolated shoulder/side pockets with matching HU values while
    # preserving airway voxels below the superior-to-inferior cutoff.
    candidate = air_mask | trachea_air_mask
    connectivity = ndi.generate_binary_structure(3, 1)
    labels, component_count = ndi.label(candidate, structure=connectivity)
    seed_labels = np.unique(labels[trachea_air_mask]) if np.any(trachea_air_mask) else np.array([], dtype=labels.dtype)
    seed_labels = seed_labels[seed_labels != 0]
    if seed_labels.size:
        air_mask = np.isin(labels, seed_labels)
    else:
        air_mask = candidate
    _, island_count = ndi.label(air_mask, structure=connectivity)
    return air_mask, island_count


def trim_lateral_air(air_mask, solid_body_mask, ijk_to_ras, margin_mm,
                     seed_mask=None, max_seed_distance_mm=None):
    """Keep Air inside a directional clearance along patient left/right."""
    if margin_mm <= 0:
        return air_mask
    linear = np.array([
        [ijk_to_ras.GetElement(row, col) for col in range(3)]
        for row in range(3)
    ])
    direction_kji = np.linalg.solve(linear, [1.0, 0.0, 0.0])[::-1]
    # Sample the RAS X line densely enough to visit neighboring grid voxels.
    samples = int(np.ceil(2 * margin_mm * np.max(np.abs(direction_kji))))
    distances = np.linspace(-margin_mm, margin_mm, 2 * samples + 1)
    offsets = np.rint(distances[:, None] * direction_kji).astype(int)
    extent = np.max(np.abs(offsets), axis=0)
    footprint = np.zeros(tuple(2 * extent + 1), dtype=bool)
    footprint[tuple((offsets + extent).T)] = True
    interior = ndi.binary_erosion(solid_body_mask, structure=footprint)
    trimmed = air_mask & interior
    if seed_mask is None or max_seed_distance_mm is None or max_seed_distance_mm <= 0:
        return trimmed

    # Keep threshold-derived air near the central airway seed. This removes
    # lateral shoulder pockets that happen to have air-like HU values.
    seed_indices = np.nonzero(seed_mask)
    if len(seed_indices[0]) == 0:
        return trimmed
    seed_i = seed_indices[2].astype(np.float32)
    seed_j = seed_indices[1].astype(np.float32)
    seed_k = seed_indices[0].astype(np.float32)
    center_x = float(np.median(
        ijk_to_ras.GetElement(0, 0) * seed_i
        + ijk_to_ras.GetElement(0, 1) * seed_j
        + ijk_to_ras.GetElement(0, 2) * seed_k
        + ijk_to_ras.GetElement(0, 3)
    ))
    i_grid = np.arange(air_mask.shape[2], dtype=np.float32)[None, :]
    j_grid = np.arange(air_mask.shape[1], dtype=np.float32)[:, None]
    corridor = np.empty(air_mask.shape, dtype=bool)
    for k in range(air_mask.shape[0]):
        x = (
            ijk_to_ras.GetElement(0, 0) * i_grid
            + ijk_to_ras.GetElement(0, 1) * j_grid
            + ijk_to_ras.GetElement(0, 2) * k
            + ijk_to_ras.GetElement(0, 3)
        )
        corridor[k] = np.abs(x - center_x) <= float(max_seed_distance_mm)
    return trimmed & corridor


def create_fat_mask(solid_body_mask, occupied_mask):
    """Assign the unoccupied part of the solid body envelope to Fat."""
    return solid_body_mask & ~occupied_mask
