from .faults import Rejected
from .limits import MAX_REQUEST


def body(handler):
    lengths = handler.headers.get_all('Content-Length')
    if handler.headers.get('Transfer-Encoding') or not lengths or len(lengths) != 1:
        raise Rejected('request_length')
    length = lengths[0]
    if len(length) > 9 or not length.isascii() or not length.isdigit():
        raise Rejected('request_length')
    count = int(length)
    if count > MAX_REQUEST:
        raise Rejected('request_capacity')
    try:
        data = handler.rfile.read(count)
    except TimeoutError:
        raise Rejected('request_timeout') from None
    if len(data) != count:
        raise Rejected('request_short')
    return data


def send(handler, reply):
    handler.send_response(reply.status)
    handler.send_header('Content-Type', reply.mime)
    handler.send_header('Content-Length', str(len(reply.content)))
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('Content-Security-Policy', "default-src 'self'; object-src 'none'; frame-ancestors 'none'")
    if reply.filename:
        handler.send_header('Content-Disposition', f'attachment; filename="{reply.filename}"')
    for name, value in (reply.headers or {}).items():
        handler.send_header(name, value)
    handler.end_headers()
    handler.wfile.write(reply.content)
