import struct
class Table:
    def __init__(s,x,t):
        s.x=x;s.t=t
        s.crc,s.ver,s.rs,s.cnt=struct.unpack_from('<4I',x,t)
        s.cap,s.rec_cnt=struct.unpack_from('<HH',x,t+20)
        s.nf=struct.unpack_from('<I',x,t+28)[0]
        s.fields=[]
        for i in range(s.nf):
            typ,off,tag,bits=struct.unpack_from('<IIII',x,t+40+16*i)
            s.fields.append((struct.pack('<I',tag).decode('latin1'),typ,off,bits))
        s.rec0=t+40+16*s.nf
    n = property(lambda s: s.rec_cnt)
    def rec(s,i):
        a=s.rec0+i*s.rs; return s.x[a:a+s.rs]
    @staticmethod
    def getbits(r,off,bits):
        # little-endian bit order? try both externally
        v=int.from_bytes(r,'little')
        return (v>>off)&((1<<bits)-1)

def load_all(x,base=0x1b8):
    ents=[struct.unpack_from('<4sI',x,0x18+8*i) for i in range(52)]
    tabs=[]
    for i,(tag,o) in enumerate(ents):
        T=Table(x,base+o);T.end=T.rec0+T.cap*T.rs
        T.idx=i;T.tag=tag.decode('latin1');tabs.append(T)
    return tabs
def intfields(T): return [f for f in T.fields if f[1]==3]
def val(T,i,f):
    r=T.rec(i);v=int.from_bytes(r,'little')
    return (v>>f[2])&((1<<f[3])-1)

def load_by_tag(x,base=0x1b8):
    ents=[struct.unpack_from('<4sI',x,0x18+8*i) for i in range(52)]
    out={}
    for tag,o in ents:
        T=Table(x,base+o);T.end=T.rec0+T.cap*T.rs
        T.tag=tag.decode('latin1');out[T.tag]=T
    return out

