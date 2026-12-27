"""業者に置く束の暗号。age 形式（X25519 と ChaCha20-Poly1305）を pyrage に任せる。

鍵は 2 種類ある。仕事ごとの鍵は、束を業者の機械の中で開くために使い捨てる。
手元の鍵は、業者から戻す重みと候補を守る。秘密の側は手元から出さない。
"""

from dataclasses import dataclass, field
from pathlib import Path

import pyrage

from profile_photo.errors import UserFacingError
from profile_photo.workspace import write_private

_HOME_KEY_NAME = "home.key"


@dataclass(frozen=True)
class KeyPair:
    secret: str = field(repr=False)
    recipient: str


def new_key_pair() -> KeyPair:
    identity = pyrage.x25519.Identity.generate()
    return KeyPair(str(identity), str(identity.to_public()))


def home_key_pair(keys_folder: Path) -> KeyPair:
    """手元の鍵を読む。無ければ作る。失くすと、業者から戻した物を開けなくなる。"""
    path = keys_folder / _HOME_KEY_NAME
    if not path.exists():
        write_private(path, new_key_pair().secret.encode("ascii"))
    secret = path.read_text(encoding="ascii").strip()
    return KeyPair(secret, str(_read_identity(secret).to_public()))


def seal(content: bytes, recipient: str) -> bytes:
    try:
        return pyrage.encrypt(content, [pyrage.x25519.Recipient.from_str(recipient)])
    except pyrage.RecipientError as err:
        raise UserFacingError("暗号の宛先の形が違います。") from err


def open_sealed(sealed: bytes, secret: str) -> bytes:
    try:
        return pyrage.decrypt(sealed, [_read_identity(secret)])
    except pyrage.DecryptError as err:
        raise UserFacingError("束を開けません。鍵が違うか、中身が壊れています。") from err


def _read_identity(secret: str) -> pyrage.x25519.Identity:
    try:
        return pyrage.x25519.Identity.from_str(secret)
    except pyrage.IdentityError as err:
        raise UserFacingError("鍵の形が違います。") from err
