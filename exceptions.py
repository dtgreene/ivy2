class ClientUnavailableError(Exception):
    pass


class ReceiveTimeoutError(Exception):
    pass


class AckError(Exception):
    pass


class LowBatteryError(Exception):
    pass


class CoverOpenError(Exception):
    pass


class NoPaperError(Exception):
    pass


class WrongSmartSheetError(Exception):
    pass


class PrinterBusyError(Exception):
    pass


class PaperJamError(Exception):
    pass


class PrintTimeoutError(Exception):
    pass


class PrinterError(Exception):
    """An error reported by the printer that has no dedicated exception."""
