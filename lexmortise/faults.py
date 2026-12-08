class Rejected(ValueError):
    def __init__(self, code, offset=None, block=None, scope='wire'):
        super().__init__(code)
        self.code = code
        self.offset = offset
        self.block = block
        self.scope = scope

    def public(self):
        result = {'code': self.code}
        if self.offset is not None:
            result.update(offset=self.offset, scope=self.scope)
        if self.block is not None:
            result['block'] = self.block
        return result
