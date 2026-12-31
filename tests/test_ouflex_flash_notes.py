"""Cross-check the published legacy Ouflex layout without firmware or hardware."""

import json
from pathlib import Path


NOTES = Path(__file__).resolve().parents[1] / "docs/ouman/ouflex/research"
DATA = json.loads((NOTES / "flash-2026-12-31.json").read_text(encoding="utf-8"))


def test_reference_layout_and_documented_sizes():
    page = (NOTES / "FLASH-2026-12-31.md").read_text(encoding="utf-8")
    parts = DATA["inferred_dataflash_partitions"]
    assert [part["name"] for part in parts] == ["ROM-boot", "Environment", "U-Boot", "Kernel"]
    assert [part["bytes"] for part in parts[:3]] == [16896, 16896, 236544]
    assert {image["linux"] for image in DATA["kernels"]} == {"2.6.27", "2.6.38"}
    for image in DATA["kernels"]:
        assert image["rootfs_window_bytes"] == 8 * 1024**2
        assert sum(part["pages"] for part in parts) == image["pages"] == 8192
        assert len(image["partition_table_file_offsets"]) == len(parts)
        for part, offset in zip(parts, image["partition_table_file_offsets"]):
            assert 0 < int(offset, 16) < image["bytes"]
            assert part["bytes"] == part["pages"] * image["page_bytes"]
            assert f'| {part["name"]} | {part["pages"]:,} | {part["bytes"]:,} |' in page
        assert image["bytes"] <= parts[-1]["bytes"]
    assert sum(part["bytes"] for part in parts) == 4325376


def test_platform_comparison_scope():
    comparison = DATA["platform_comparison"]
    assert comparison["direct_files"] + comparison["factory_backup_files"] == comparison["matching_files"] == 43
    assert comparison["full_flash_read"] is False
    assert comparison["running_executable_verified"] is False


def test_u15_geometry_is_separate_from_the_reference_dataflash_layout():
    nand = DATA["u15"]
    page = nand["data_bytes_per_page"]
    pages = nand["blocks"] * nand["pages_per_block"]
    assert page * pages == nand["nominal_data_bytes"] == 256 * 1024**2
    assert nand["spare_bytes_per_page"] * pages == 8 * 1024**2
    first = DATA["inferred_dataflash_partitions"][0]["bytes"]
    assert divmod(first, page) == (8, 512)
    assert divmod(first, page + nand["spare_bytes_per_page"]) == (8, 0)
    assert nand["nand_read"] is False
    assert nand["mtd_mapping_confirmed"] is False
    for image in DATA["kernels"]:
        setup = image["emulated_board_init"]
        assert setup["parallel_driver"] == "physmap-flash"
        assert setup["spi_flash_driver"] == "mtd_dataflash"
        assert setup["nand_registration_observed"] is False
