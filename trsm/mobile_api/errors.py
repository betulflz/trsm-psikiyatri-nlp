"""Mobil kayıt akışlarının ortak hata türü."""


class RecordError(ValueError):
    """Kullanıcıya gösterilebilir kayıt hatası. İletiler hasta adı içermez."""

    def __init__(self, code, message, hasta_id=None, extra=None):
        super().__init__(message)
        self.code = code
        self.hasta_id = hasta_id
        self.extra = extra or {}
