"""Live save folders on this machine. The converter never writes into or below one of them."""

from pathlib import Path

HOME = Path.home()
STEAM_USERDATA = HOME / ".local/share/Steam/userdata"
SRTT_FOLDER = HOME / "Faugus/saints-row-the-third/drive_c/users/steamuser/AppData/Local/Saints Row The Third"
# One Remastered (app 978300) folder per Steam account that has played it.
SRTTR_FOLDERS = sorted(STEAM_USERDATA.glob("*/978300/remote"))

# The default folder per edition (tools/capture.py). With no Remastered folder found, fall back to
# Steam's userdata folder, which still keeps the converter out of every account's saves.
SAVE_FOLDERS = {
    "srtt": SRTT_FOLDER,
    "srttr": SRTTR_FOLDERS[0] if SRTTR_FOLDERS else STEAM_USERDATA,
}
# Every folder the converter refuses to write into.
LIVE_FOLDERS = (SRTT_FOLDER, *SRTTR_FOLDERS, STEAM_USERDATA)
