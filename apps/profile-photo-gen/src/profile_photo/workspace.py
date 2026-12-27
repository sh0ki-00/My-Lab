"""顔写真の置き場。git の外で、持ち主だけが読める権限にする（仕様書 10-3、NFR-E-001）。"""

import os
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from profile_photo.errors import UserFacingError

OWNER_ONLY_DIR = 0o700
OWNER_ONLY_FILE = 0o600
HOME_VARIABLE = "PROFILE_PHOTO_HOME"
# 外のクラウドへ自動で写される場所。「顔写真を置く外の相手は 1 社だけ」の約束が破れる。
_SYNCED_FOLDER_NAMES = frozenset(
    {
        "desktop",
        "documents",
        "cloudstorage",
        "mobile documents",
        "my drive",
        "マイドライブ",
        "box",
        "box sync",
        "nextcloud",
        "mega",
    }
)
# 「OneDrive - 会社名」「会社名 Dropbox」のように、前や後ろに語が付く物がある。
_SYNCED_SERVICES = re.compile(
    r"dropbox|onedrive|google ?(drive|ドライブ)|icloud|pcloud ?drive|proton ?drive"
)


@dataclass(frozen=True)
class Workspace:
    root: Path

    @property
    def photos(self) -> Path:
        return self.root / "photos"

    @property
    def models(self) -> Path:
        return self.root / "models"

    @property
    def keys(self) -> Path:
        return self.root / "keys"

    @property
    def bundles(self) -> Path:
        return self.root / "bundles"

    @property
    def folders(self) -> tuple[Path, ...]:
        return (self.photos, self.models, self.keys, self.bundles)

    @property
    def consent_file(self) -> Path:
        return self.root / "consent.json"

    @property
    def memo_file(self) -> Path:
        return self.root / "memo.csv"


def default_root() -> Path:
    configured = os.environ.get(HOME_VARIABLE)
    return Path(configured).expanduser() if configured else Path.home() / "ProfilePhotoData"


def open_workspace(root: Path) -> Workspace:
    """置き場を確かめ、無ければ作る。危ない場所なら、作らずに止まる。"""
    workspace = locate_workspace(root)
    refuse_unsafe_place(workspace)
    for folder in (workspace.root, *workspace.folders):
        folder.mkdir(mode=OWNER_ONLY_DIR, parents=True, exist_ok=True)
        folder.chmod(OWNER_ONLY_DIR)
    return workspace


def locate_workspace(root: Path) -> Workspace:
    """場所を確かめずに指すだけ。危ない場所からも、同意の取り消しはできるようにするため。"""
    return Workspace(root.expanduser().resolve())


def refuse_unsafe_place(workspace: Workspace) -> None:
    for path in _paths_in_use(workspace):
        # 中の 1 つだけを別の場所へつないだときも、つないだ先を見る。
        _refuse_git_tree(path.resolve())
        _refuse_synced_folder(path.resolve())


def _paths_in_use(workspace: Workspace) -> Iterator[Path]:
    yield from (workspace.root, workspace.consent_file, workspace.memo_file)
    for folder in workspace.folders:
        yield folder
        if folder.is_dir():
            # ふつうのファイルは親と同じ場所にあるので、よそへつないだ物だけを見る。
            yield from (one for one in folder.iterdir() if one.is_symlink())


def write_private(path: Path, content: bytes) -> None:
    """持ち主だけが読めるファイルを、書きかけを残さずに置く。"""
    partial = path.with_name(path.name + ".partial")
    partial.unlink(missing_ok=True)
    descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, OWNER_ONLY_FILE)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(content)
    partial.replace(path)


def _refuse_git_tree(root: Path) -> None:
    for folder in (root, *root.parents):
        if (folder / ".git").exists():
            raise UserFacingError(
                f"顔写真の置き場が git の中です（{folder}）。git の外の場所を指定してください。"
            )


def _refuse_synced_folder(root: Path) -> None:
    for part in root.parts:
        name = unicodedata.normalize("NFKC", part).lower()
        if name in _SYNCED_FOLDER_NAMES or _SYNCED_SERVICES.search(name):
            raise UserFacingError(
                f"「{part}」は、クラウドへ自動で写されることがある場所です。"
                "別の場所を指定してください。"
            )
