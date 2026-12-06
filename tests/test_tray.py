"""Tests für die dynamische Tray-Icon-Erzeugung (auch ohne Display/X11)."""

import subprocess
import sys

from pdf_autoprinter.tray import create_tray_icon_image


def test_tray_icon_images_differ_between_states() -> None:
    active_img = create_tray_icon_image(paused=False, has_error=False)
    paused_img = create_tray_icon_image(paused=True, has_error=False)
    error_img = create_tray_icon_image(paused=False, has_error=True)

    assert active_img.size == (64, 64)
    assert paused_img.size == (64, 64)
    assert error_img.size == (64, 64)
    assert active_img.tobytes() != paused_img.tobytes()
    assert active_img.tobytes() != error_img.tobytes()


def test_importing_tray_does_not_eagerly_import_pystray() -> None:
    code = (
        "import sys; "
        "import pdf_autoprinter.tray as t; "
        "assert 'pystray' not in sys.modules; "
        "assert t.create_tray_icon_image(False).size == (64, 64)"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
