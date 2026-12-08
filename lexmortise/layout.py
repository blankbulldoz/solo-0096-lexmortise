from struct import Struct

MAGIC = b'LXM!'
HEADER = Struct('>4sBBHH')
BLOCK = Struct('>BHIII')
SIZE16 = Struct('>H')
SEAL_SIZE = 32
RAW = 0
ZLIB = 1
