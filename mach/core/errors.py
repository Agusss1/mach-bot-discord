"""Errores de dominio. Sus mensajes se muestran al usuario (en español)."""


class MachError(Exception):
    """Error esperable que debe mostrarse al usuario."""


class ValidationError(MachError):
    pass


class InvalidStateError(MachError):
    pass


class PermissionDenied(MachError):
    pass


class NotConfiguredError(MachError):
    pass
