"""利用者に、そのまま見せる誤り。"""


class UserFacingError(Exception):
    """文面が利用者への説明になっている誤り。CLI は文面だけを出して止まる。"""
