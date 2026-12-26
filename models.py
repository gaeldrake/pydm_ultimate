"""
PyDM Ultimate v4.2 — Data Models
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Dict, Optional


# ── Enums ─────────────────────────────────────────────────────────

class DownloadStatus(Enum):
    QUEUED     = auto()
    DOWNLOADING = auto()
    PAUSED     = auto()
    COMPLETED  = auto()
    FAILED     = auto()
    MERGING    = auto()
    WAITING    = auto()
    CANCELLED  = auto()
    EXTRACTING = auto()

    def display_name(self) -> str:
        names = {
            DownloadStatus.QUEUED:      "En attente",
            DownloadStatus.DOWNLOADING: "Téléchargement",
            DownloadStatus.PAUSED:      "Pausé",
            DownloadStatus.COMPLETED:   "Terminé",
            DownloadStatus.FAILED:      "Échoué",
            DownloadStatus.MERGING:     "Fusion...",
            DownloadStatus.WAITING:     "Planifié",
            DownloadStatus.CANCELLED:   "Annulé",
            DownloadStatus.EXTRACTING:  "Extraction...",
        }
        return names.get(self, self.name)


class DownloadType(Enum):
    HTTP  = auto()
    FTP   = auto()
    SFTP  = auto()
    VIDEO = auto()


class LinkStatus(Enum):
    PENDING    = "pending"
    PROCESSING = "processing"
    AVAILABLE  = "available"
    FAILED     = "failed"


# ── Download dataclasses ──────────────────────────────────────────

@dataclass
class SegmentInfo:
    index:      int
    start_byte: int
    end_byte:   int
    downloaded: int  = 0
    completed:  bool = False
    temp_file:  str  = ""

    @property
    def total_size(self) -> int:
        return self.end_byte - self.start_byte + 1

    @property
    def progress(self) -> float:
        if self.total_size <= 0:
            return 0.0
        return min(100.0, (self.downloaded / self.total_size) * 100)


@dataclass
class DownloadItem:
    id:              str            = field(default_factory=lambda: str(uuid.uuid4())[:8])
    url:             str            = ""
    filename:        str            = ""
    save_path:       str            = ""
    total_size:      int            = 0
    downloaded_size: int            = 0
    status:          DownloadStatus = DownloadStatus.QUEUED
    download_type:   DownloadType   = DownloadType.HTTP
    category:        str            = "Other"
    platform:        str            = "http"
    num_segments:    int            = 8
    speed:           float          = 0.0
    eta_seconds:     int            = 0
    date_added:      str            = field(default_factory=lambda: datetime.now().isoformat())
    date_completed:  str            = ""
    resumable:       bool           = True
    error_message:   str            = ""
    retry_count:     int            = 0
    headers:         Dict[str, str] = field(default_factory=dict)
    notes:           str            = ""
    save_dir:        str            = ""      # dossier de sortie (vidéo)
    filename_auto:   bool           = False   # nom déduit de l'URL → le serveur peut le corriger
    error_retryable: bool           = False
    next_retry_at:   float          = 0.0     # timestamp du prochain essai auto
    options:         Dict[str, object] = field(default_factory=dict)  # surcharges par téléchargement
    # Video
    video_title:         str  = ""
    video_quality:       str  = "best"
    video_extract_audio: bool = False
    is_playlist:         bool = False
    playlist_items:      str  = ""             # "1-3,5,9"
    playlist_total:      int  = 0
    # FTP
    ftp_username: str = ""
    ftp_password: str = ""
    ftp_port:     int = 21

    @property
    def progress(self) -> float:
        if self.total_size <= 0:
            return 0.0
        return min(100.0, (self.downloaded_size / self.total_size) * 100)

    @property
    def is_active(self) -> bool:
        return self.status in (
            DownloadStatus.DOWNLOADING,
            DownloadStatus.MERGING,
            DownloadStatus.EXTRACTING,
        )

    @property
    def folder(self) -> str:
        """Dossier contenant (ou destiné à contenir) le fichier."""
        import os
        if self.save_dir:
            return self.save_dir
        return os.path.dirname(self.save_path) if self.save_path else ""

    def to_dict(self) -> dict:
        d = {}
        for k, v in self.__dict__.items():
            d[k] = v.name if isinstance(v, Enum) else v
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "DownloadItem":
        # FIX: copy to avoid mutating caller's dict
        data = dict(data)
        for field_name, enum_cls in [("status", DownloadStatus),
                                     ("download_type", DownloadType)]:
            if field_name in data and isinstance(data[field_name], str):
                try:
                    data[field_name] = enum_cls[data[field_name]]
                except KeyError:
                    # FIX: fall back to a valid enum, never leave str in place
                    data[field_name] = (DownloadStatus.QUEUED
                                        if enum_cls is DownloadStatus
                                        else DownloadType.HTTP)
        valid_fields = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in valid_fields})

# ── Link queue dataclass ──────────────────────────────────────────

# FIX: hash/eq coherence on LinkItem. Previously __hash__ used video_id
# but @dataclass generated __eq__ over all fields → set/dict dedup broken.
@dataclass
class LinkItem:
    url:              str
    video_id:         str
    status:           LinkStatus = LinkStatus.PENDING
    is_playlist:      bool       = False
    playlist_index:   int        = 0
    playlist_total:   int        = 0
    title:            str        = ""
    duration:         int        = 0
    views:            int        = 0
    channel:          str        = ""
    filesize:         int        = 0
    playlist_count:   int        = 0
    playlist_entries: list       = field(default_factory=list)
    video_info:       dict       = field(default_factory=dict)
    error:            str        = ""
    selected:         bool       = True
    added_at:         datetime   = field(default_factory=datetime.now)
    started_at:       Optional[datetime] = None

    def __eq__(self, other):
        if not isinstance(other, LinkItem):
            return NotImplemented
        return self.video_id == other.video_id

    def __hash__(self):
        return hash(self.video_id)




