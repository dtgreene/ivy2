import time
import queue
from loguru import logger

from .task import (
    StartSessionTask,
    GetStatusTask,
    GetPrintStatusTask,
    GetSettingTask,
    SetSettingTask,
    GetPrintReadyTask,
    RebootTask,
    ACK_PRINT_DATA_RECEIVED,
    QUEUE_STATUS_READY,
    QUEUE_STATUS_PREPARING,
    QUEUE_STATUS_PRINTING,
    QUEUE_STATUS_PAPER_JAM
)
from . import image

from .exceptions import (
    ClientUnavailableError,
    ReceiveTimeoutError,
    AckError,
    LowBatteryError,
    CoverOpenError,
    NoPaperError,
    WrongSmartSheetError,
    PrinterBusyError,
    PaperJamError,
    PrintTimeoutError,
    PrinterError
)
from .client import ClientThread
from .utils import parse_incoming_message

PRINT_BATTERY_MIN = 30
PRINT_DATA_CHUNK = 990

# the time between status checks while waiting for a print (in seconds)
PRINT_POLL_FIRST = 1
PRINT_POLL_INTERVAL = 5

# error codes reported by the printer
PRINTER_ERRORS = {
    17: (PrinterBusyError, "The printer is busy"),
    18: (PrinterError, "The printer is too hot"),
    19: (PrinterError, "The printer is too cold"),
    20: (LowBatteryError, "The battery is too low"),
    21: (CoverOpenError, "The cover is open"),
    22: (NoPaperError, "There is no paper"),
    23: (WrongSmartSheetError, "Wrong smart sheet"),
    33: (PrinterError, "Print data error"),
    34: (CoverOpenError, "The cover is open"),
    35: (NoPaperError, "There is no paper"),
    36: (WrongSmartSheetError, "Wrong smart sheet"),
    37: (PrinterError, "Camera write error"),
}


class Ivy2Printer:
    def __init__(self):
        self.client = ClientThread()

    def connect(self, mac_address, port=1):
        # close any existing connection; threads can only be started once so
        # each connection needs a new client
        self.disconnect()
        self.client = ClientThread()
        self.client.connect(mac_address, port)

        try:
            battery_level, mtu = self.__start_session()
        except BaseException:
            self.disconnect()
            raise

        logger.debug("Connected; Battery level: {}; MTU: {}".format(battery_level, mtu))

    def disconnect(self):
        self.client.disconnect()
    
    def is_connected(self):
        return self.client.alive.is_set()

    def print(self, target, auto_crop=True, transfer_timeout=60, wait=False, print_timeout=120, process=None):
        image_data = bytes()

        if type(target) is str:
            image_data = image.prepare_image(target, auto_crop, process=process)
        elif type(target) is bytes:
            image_data = target
        else:
            raise ValueError(
                "Unsupported target; expected string or bytes but got {}".format(
                    type(target)
                )
            )

        image_length = len(image_data)

        self.check_print_worthiness()
        self.get_setting()

        # setup the printer to receive the image data
        queue_status, error_code = self.get_print_ready(image_length)

        if queue_status in (QUEUE_STATUS_PREPARING, QUEUE_STATUS_PRINTING):
            raise PrinterBusyError("The printer is already printing")

        self.__check_print_errors(queue_status, error_code)

        # split up the image and add to the client queue
        start_index = 0
        while True:
            end_index = min(start_index + PRINT_DATA_CHUNK, image_length)
            image_chunk = image_data[start_index:end_index]

            self.client.outbound_q.put(image_chunk)

            if end_index >= image_length:
                break

            start_index = end_index

        logger.debug("Beginning data transfer...")

        # wait longer than usual since the transfer takes some time
        response = self.__receive_message(transfer_timeout)
        self.__check_ack(response, ACK_PRINT_DATA_RECEIVED)
        self.__check_error_code(response[3])

        logger.debug("Data transfer complete! Printing should begin in a moment")

        if wait:
            self.__wait_for_print(print_timeout)

    def reboot(self):
        return self.__perform_task(RebootTask())

    def get_status(self):
        return self.__perform_task(GetStatusTask())

    def get_setting(self):
        return self.__perform_task(GetSettingTask())

    def set_setting(self, auto_power_off):
        """Sets the auto power off setting on the printer.
        
        auto_power_off: Time in minutes before the printer turns off without any
        activity. Supported values are 3, 5, and 10.
        """
        # both settings are always written, so send the current color back unchanged
        color_id = self.get_setting()[4]

        return self.__perform_task(SetSettingTask(auto_power_off, color_id))

    def get_print_ready(self, length):
        return self.__perform_task(GetPrintReadyTask(length))

    def check_print_worthiness(self):
        (
            error_code,
            battery_level,
            _,
            is_cover_open,
            is_no_paper,
            is_wrong_smart_sheet,
            _,
            is_wrong_paper,
            _
        ) = self.get_status()

        if error_code != 0:
            logger.error(
                "Status contains a non-zero error code: {}",
                error_code
            )

        if battery_level < PRINT_BATTERY_MIN:
            raise LowBatteryError()

        if is_cover_open:
            raise CoverOpenError()

        if is_no_paper:
            raise NoPaperError()

        if is_wrong_smart_sheet:
            raise WrongSmartSheetError()

        # the official app only warns about this and prints anyway
        if is_wrong_paper:
            logger.warning("The printer reports the wrong type of paper")

    def __wait_for_print(self, timeout):
        deadline = time.monotonic() + timeout
        delay = PRINT_POLL_FIRST

        while time.monotonic() + delay < deadline:
            time.sleep(delay)
            delay = PRINT_POLL_INTERVAL

            queue_status, error_code, progress = self.__perform_task(GetPrintStatusTask())

            if queue_status == QUEUE_STATUS_READY:
                logger.debug("Printing complete!")
                return

            if queue_status not in (QUEUE_STATUS_PREPARING, QUEUE_STATUS_PRINTING):
                self.__check_print_errors(queue_status, error_code)

            logger.debug("Printing; progress: {}", progress)

        raise PrintTimeoutError("The print did not finish within {} seconds".format(timeout))

    def __check_print_errors(self, queue_status, error_code):
        # a paper jam is only reported by the queue status
        if queue_status == QUEUE_STATUS_PAPER_JAM:
            raise PaperJamError("There is a paper jam")

        self.__check_error_code(error_code)

        if queue_status != QUEUE_STATUS_READY:
            raise PrinterError("Unexpected queue status: {}".format(queue_status))

    def __check_error_code(self, error_code):
        if error_code == 0:
            return

        error, message = PRINTER_ERRORS.get(error_code, (PrinterError, "Unknown error"))
        raise error("{} (error code {})".format(message, error_code))

    def __check_ack(self, response, ack):
        if response[2] != ack:
            raise AckError("Got invalid ack; expected {} but got {}".format(
                ack, response[2]
            ))

    def __start_session(self):
        return self.__perform_task(StartSessionTask())

    def __perform_task(self, task):
        # send the task's message
        self.__send_message(task.get_message())
        response = self.__receive_message()

        self.__check_ack(response, task.ack)

        # process and return the response
        return task.process_response(response)

    def __send_message(self, message):
        if not self.client.alive.is_set():
            raise ClientUnavailableError()

        # add the message to the client thread's outbound queue
        self.client.outbound_q.put(message)

    def __receive_message(self, timeout=5):
        start = int(time.time())
        while int(time.time()) < (start + timeout):
            if not self.client.alive.is_set():
                raise ClientUnavailableError("")

            # waiting on the printer counts as activity
            self.client.keep_alive()

            try:
                # attempt to read the client thread's inbound queue
                response = parse_incoming_message(
                    self.client.inbound_q.get(True, 0.1)
                )

                logger.debug(
                    "Received message: ack: {}, error: {}",
                    response[2],
                    response[3]
                )
                return response
            except queue.Empty:
                pass

        raise ReceiveTimeoutError()
