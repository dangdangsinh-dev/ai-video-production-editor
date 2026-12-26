"""Report static PE section equality without running or modifying binaries."""
import hashlib
import pathlib
import struct
import sys

def inspect(name):
    data = pathlib.Path(name).read_bytes()
    if data[:2] != b'MZ' or len(data) < 64:
        raise ValueError('not a PE file')
    offset, = struct.unpack_from('<I', data, 0x3c)
    if data[offset:offset+4] != b'PE\0\0':
        raise ValueError('invalid PE signature')
    machine, count, _, _, _, opt_size, _ = struct.unpack_from('<HHIIIHH', data, offset + 4)
    if not 0 < count <= 96:
        raise ValueError('invalid section count')
    opt = offset + 24
    entry, = struct.unpack_from('<I', data, opt + 16)
    cursor = opt + opt_size
    sections = {}
    for i in range(count):
        pos = cursor + 40*i
        key = data[pos:pos+8].split(b'\0')[0].decode('ascii','replace')
        _, rva, size, ptr = struct.unpack_from('<IIII', data, pos+8)
        if ptr+size > len(data):
            raise ValueError('section exceeds file')
        if key in sections:
            raise ValueError('duplicate section name')
        sections[key] = (rva, size, hashlib.sha256(data[ptr:ptr+size]).hexdigest())
    return machine, entry, sections

if __name__ == '__main__':
    a,b = map(inspect,sys.argv[1:3])
    print(f'Machine type identical: {a[0]==b[0]}')
    print(f'Entry point identical: {a[1]==b[1]}')
    for key in sorted(a[2].keys()|b[2].keys()):
        left,right=a[2].get(key),b[2].get(key)
        result = 'identical' if left==right else 'different or absent'
        print(f'{key}: {result}')
    print('Section comparison is only a diagnostic; matching sections do not prove safety.')
