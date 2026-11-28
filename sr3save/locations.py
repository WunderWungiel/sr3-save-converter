"""This machine's live save folders. The converter never writes into or below one of them."""

from pathlib import Path

HOME = Path.home()
SAVE_FOLDERS = {
    "srtt": HOME / "Faugus/saints-row-the-third/drive_c/users/steamuser/AppData/Local/Saints Row The Third",
    "srttr": HOME / ".local/share/Steam/userdata/<steam-id>/978300/remote",
}
