from .faults import Rejected


class Cursor:
    def __init__(self, data, *, origin=0, block=None):
        self.data = data
        self.origin = origin
        self.block = block
        self.at = 0

    def problem(self, code, at=None):
        return Rejected(code, self.origin + (self.at if at is None else at), self.block,
                        'expanded' if self.block is not None else 'wire')

    def take(self, size):
        end = self.at + size
        if end > len(self.data):
            raise self.problem('short_input')
        data = self.data[self.at:end]
        self.at = end
        return bytes(data)

    def number(self):
        return self.take(1)[0]

    def unpack(self, layout):
        return layout.unpack(self.take(layout.size))

    def string(self, size, validator, encoding='utf-8'):
        start = self.at
        try:
            return validator(self.take(size).decode(encoding))
        except UnicodeDecodeError as error:
            raise self.problem('invalid_encoding', start + error.start) from None
        except Rejected as error:
            if error.offset is not None:
                raise
            raise self.problem(error.code, start) from None

    def done(self, code):
        if self.at != len(self.data):
            raise self.problem(code)
