import tempfile
from pathlib import Path

REAL_SAMPLE = Path("data/samples/sample/images/00000013_005.png")


def sample_image_path() -> str:
    if REAL_SAMPLE.exists():
        return str(REAL_SAMPLE)

    from tests.conftest import make_xray_png

    target = Path(tempfile.gettempdir()) / "mahia_synthetic_00000013_005.png"
    if not target.exists():
        target.write_bytes(make_xray_png())
    return str(target)
