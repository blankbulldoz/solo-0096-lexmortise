from argparse import ArgumentParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from .assets import static_reply
from .faults import Rejected
from .intake import read_document
from .reply import json_reply
from . import review
from .routes import POST, get_api
from .transport import body, send

API = '/lexmortise/api/'
STATUSES = {'route_missing': 404, 'request_capacity': 413, 'request_timeout': 408,
            'request_length': 400, 'request_json': 400, 'request_short': 400,
            'review_record_missing': 404}


class WorkshopServer(ThreadingHTTPServer):
    def __init__(self, address):
        self.slots = BoundedSemaphore(6)
        super().__init__(address, Handler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5.0)
        return connection, address

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            try:
                request.sendall(b'HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n')
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def run_method(self, method):
        try:
            path = urlsplit(self.path).path
        except ValueError:
            path = ''
        try:
            if method == 'GET' and (reply := static_reply(path)) is not None:
                pass
            elif not path.startswith(API):
                raise Rejected('route_missing')
            elif method == 'GET':
                reply = get_api(path[len(API):])
            elif (operation := POST.get(path[len(API):])) is not None:
                reply = operation(read_document(body(self)))
            else:
                raise Rejected('route_missing')
        except Rejected as error:
            reply = json_reply({'error': error.public()}, STATUSES.get(error.code, 422))
        try:
            send(self, reply)
        except (ConnectionError, TimeoutError):
            pass

    def do_GET(self):
        self.run_method('GET')

    def do_POST(self):
        self.run_method('POST')


def main():
    parser = ArgumentParser(description='启动词榫工位')
    parser.add_argument('--port', type=int, default=8646)
    parser.add_argument('--review-dir', default=None,
                        help='审阅记录落地目录（默认 ~/.lexmortise/review-records，亦可由 LEXMORTISE_REVIEW_DIR 指定）')
    args = parser.parse_args()
    if args.review_dir:
        review.STORE = review.ReviewStore(args.review_dir)
    with WorkshopServer(('127.0.0.1', args.port)) as server:
        print(f'词榫工位  http://127.0.0.1:{server.server_port}', flush=True)
        print(f'审阅记录目录  {review.STORE.root}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
