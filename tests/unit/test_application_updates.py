import pytest

from kai_bridge_inspection.controllers.application_controller import _version_tuple, _windows_installer


def test_update_uses_numeric_version_order() -> None:
    assert _version_tuple("v5.10.0") > _version_tuple("5.2.0")


@pytest.mark.parametrize("prefix", ["SEAM", "KAI_Bridge_Inspection"])
def test_installer_requires_matching_release_path_and_sha256(prefix: str) -> None:
    name = f"{prefix}_v5.3.0_Windows_x64_Setup.exe"
    url = f"https://github.com/petorikooru/SEAM/releases/download/v5.3.0/{name}"
    asset = {"name": name, "size": 100, "browser_download_url": url, "digest": "sha256:" + "a" * 64}
    assert _windows_installer({"tag_name": "v5.3.0", "assets": [asset]}) == (url, name, 100, "a" * 64)
    for override in ({"digest": None}, {"browser_download_url": url.replace("/SEAM/", "/other/")}):
        assert _windows_installer({"tag_name": "v5.3.0", "assets": [asset | override]}) is None
