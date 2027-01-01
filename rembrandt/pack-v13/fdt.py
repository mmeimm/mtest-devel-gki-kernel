import struct
class Node:
    __slots__=("name","props","children","parent")
    def __init__(s,name,parent=None): s.name=name; s.props=[]; s.children=[]; s.parent=parent
    def path(s):
        parts=[]; n=s
        while n and n.parent is not None: parts.append(n.name); n=n.parent
        return "/"+"/".join(reversed(parts)) if parts else "/"
    def get(s,name):
        for k,v in s.props:
            if k==name: return v
        return None
    def set(s,name,val):
        for i,(k,v) in enumerate(s.props):
            if k==name: s.props[i]=(k,val); return "replace"
        s.props.append((name,val)); return "add"
    def delete(s,name):
        n=len(s.props); s.props=[p for p in s.props if p[0]!=name]; return n-len(s.props)
def parse_fdt(data):
    magic,total,off_struct,off_strings,off_rsv,ver,compat,boot_cpuid,size_strings,size_struct=struct.unpack_from(">10I",data,0)
    assert magic==0xd00dfeed, hex(magic)
    strings=data[off_strings:off_strings+size_strings]
    def sname(o):
        e=strings.index(b"\0",o); return strings[o:e].decode()
    rsv=data[off_rsv:off_struct]  # includes terminator; preserve raw up to struct? may have padding
    # trim rsv to terminator entry
    entries=[]
    p=off_rsv
    while True:
        a,sz=struct.unpack_from(">QQ",data,p); p+=16; entries.append((a,sz))
        if a==0 and sz==0: break
    root=None; stack=[]; pos=off_struct; end=off_struct+size_struct
    while pos<end:
        tok,=struct.unpack_from(">I",data,pos); pos+=4
        if tok==1:
            e=data.index(b"\0",pos); name=data[pos:e].decode(); pos=(e+4)&~3
            node=Node(name, stack[-1] if stack else None)
            if stack: stack[-1].children.append(node)
            else: root=node
            stack.append(node)
        elif tok==2:
            stack.pop()
        elif tok==3:
            ln,noff=struct.unpack_from(">II",data,pos); pos+=8
            val=data[pos:pos+ln]; pos+=(ln+3)&~3
            stack[-1].props.append((sname(noff),bytes(val)))
        elif tok==4:
            pass
        elif tok==9:
            break
        else: raise ValueError(f"bad token {tok} at {pos-4}")
    hdr=dict(total=total,off_struct=off_struct,off_strings=off_strings,off_rsv=off_rsv,version=ver,last_comp=compat,boot_cpuid=boot_cpuid,size_strings=size_strings,size_struct=size_struct,rsv=entries)
    return root,hdr
def build_fdt(root,hdr):
    strings=b""; soff={}
    def intern(s):
        nonlocal strings
        if s not in soff:
            soff[s]=len(strings); strings+=s.encode()+b"\0"
        return soff[s]
    structb=bytearray()
    def emit(node):
        structb.extend(struct.pack(">I",1))
        nb=node.name.encode()+b"\0"; structb.extend(nb); structb.extend(b"\0"*((-len(nb))%4))
        for k,v in node.props:
            structb.extend(struct.pack(">III",3,len(v),intern(k)))
            structb.extend(v); structb.extend(b"\0"*((-len(v))%4))
        for c in node.children: emit(c)
        structb.extend(struct.pack(">I",2))
    emit(root); structb.extend(struct.pack(">I",9))
    rsv=b"".join(struct.pack(">QQ",a,s) for a,s in hdr["rsv"])
    off_rsv=40; off_struct=off_rsv+len(rsv); off_strings=off_struct+len(structb)
    total=off_strings+len(strings)
    header=struct.pack(">10I",0xd00dfeed,total,off_struct,off_strings,off_rsv,hdr["version"],hdr["last_comp"],hdr["boot_cpuid"],len(strings),len(structb))
    return header+rsv+bytes(structb)+strings
def walk(node):
    yield node
    for c in node.children: yield from walk(c)
def find(root,path):
    if path=="/": return root
    cur=root
    for part in path.strip("/").split("/"):
        nxt=[c for c in cur.children if c.name==part]
        if not nxt: return None
        cur=nxt[0]
    return cur
def cells(v):
    if v is None: return None
    return [struct.unpack_from(">I",v,i)[0] for i in range(0,len(v)-3,4)]
def pack_cells(vals): return b"".join(struct.pack(">I",v & 0xffffffff) for v in vals)
def fmt(v):
    if v is None: return "(absent)"
    if len(v)==0: return "(bool)"
    if len(v)%4==0 and all(32<=b<127 or b==0 for b in v) and v.endswith(b"\0"):
        try: return repr(v.rstrip(b"\0").decode().split("\0"))
        except: pass
    if len(v)%4==0: return "<"+" ".join(str(x) if x<0x10000000 else hex(x) for x in cells(v))+">"
    return f"bytes[{len(v)}] {v.hex()}"
