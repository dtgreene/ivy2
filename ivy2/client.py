import queue
import socket
import threading
import time

from loguru import logger

# the amount of time without any activity before disconnecting (in seconds)
AUTO_DISCONNECT_TIMEOUT = 30


class ClientThread(threading.Thread):
    def __init__(self, receive_size=4096):
        # daemon so a forgotten disconnect() can't keep the process running
        super().__init__(daemon=True)

        self.receive_size = receive_size

        self.sock = None
        self.alive = threading.Event()

        self.outbound_q = queue.Queue()
        self.inbound_q = queue.Queue()

        self.last_activity = time.monotonic()

    def connect(self, mac, port):
        # create socket and connect
        sock = socket.socket(
            socket.AF_BLUETOOTH,
            socket.SOCK_STREAM,
            socket.BTPROTO_RFCOMM
        )
        try:
            sock.connect((mac, port))
        except BaseException:
            sock.close()
            raise

        self.sock = sock
        self.keep_alive()
        self.alive.set()
        self.start()

    def keep_alive(self):
        """Reset the auto disconnect countdown."""
        self.last_activity = time.monotonic()

    def run(self):
        try:
            while self.alive.is_set():
                if time.monotonic() - self.last_activity > AUTO_DISCONNECT_TIMEOUT:
                    logger.debug("Disconnecting due to inactivity")
                    break

                self.__process_messages()
        except OSError as error:
            logger.error("Connection lost: {}", error)
        finally:
            # however the loop ended, the client is no longer usable
            self.alive.clear()
            self.sock.close()

    def __process_messages(self):
        # check that the socket is still active, an exception will be raised if it's not
        self.sock.getpeername()

        # block for sending messages
        self.sock.setblocking(True)

        # send any out bound messages
        try:
            # get the next out queue item
            message = self.outbound_q.get(True, 0.1)

            self.sock.sendall(message)
            self.keep_alive()

            time.sleep(0.02)
        except queue.Empty:
            pass

        # skip blocking for receiving messages, an exception will be raised if there's no data
        self.sock.setblocking(False)

        # receive incoming messages
        try:
            data = self.sock.recv(self.receive_size)
        except BlockingIOError:
            return

        # an empty result means the other side closed the connection
        if not data:
            raise ConnectionError("The printer closed the connection")

        self.inbound_q.put(data)

    def disconnect(self, timeout=None):
        # unset the alive event so run() will not continue; run() closes the socket
        self.alive.clear()

        # block the calling thread until this thread completes
        if self.is_alive():
            self.join(timeout)
