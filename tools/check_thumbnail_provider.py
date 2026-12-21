import ctypes as c,uuid,pathlib
v=c.c_void_p
def guid(s):return c.create_string_buffer(uuid.UUID(s).bytes_le)
def call(obj,i,*args):
 fn=c.cast(obj,c.POINTER(c.POINTER(v))).contents[i]
 return c.WINFUNCTYPE(c.c_long,v,*[type(a) for a in args])(fn)(obj,*args)
def check(hr):
 if hr<0:raise OSError(hex(hr&0xffffffff))
ole=c.windll.ole32
check(ole.CoInitializeEx(None,2))
import sys,hashlib
dll=c.WinDLL(str(pathlib.Path(sys.argv[1]).resolve()))
factory=v()
check(dll.DllGetClassObject(guid('8c313344-71ed-405e-9337-747b0719e8b6'),guid('00000001-0000-0000-c000-000000000046'),c.byref(factory)))
for filename in sys.argv[2:]:
  file=pathlib.Path(filename).resolve()
  before=hashlib.sha256(file.read_bytes()).digest()
  path=c.c_wchar_p(str(file))
  obj=v();item=v();provider=v()
  iid=guid('b824b49d-22ac-4161-ac8a-9916e8fa3f7f')
  check(call(factory,3,v(),c.cast(iid,v),c.cast(c.pointer(obj),v)))
  check(c.windll.shlwapi.SHCreateStreamOnFileW(path,32,c.byref(item)))
  check(call(obj,3,item,c.c_uint(0)))
  iid2=guid('e357fccd-a995-4576-b01f-234630154e96')
  check(call(obj,0,c.cast(iid2,v),c.cast(c.pointer(provider),v)))
  bmp=v();alpha=c.c_int()
  check(call(provider,3,c.c_uint(256),c.cast(c.pointer(bmp),v),c.cast(c.pointer(alpha),v)))
  assert bmp.value
  data=c.create_string_buffer(256*256*4)
  assert c.windll.gdi32.GetBitmapBits(bmp,len(data),data)==len(data)
  assert len(set(data.raw))>50
  c.windll.gdi32.DeleteObject(bmp)
  for ptr in (provider,obj,item):call(ptr,2)
  assert before==hashlib.sha256(file.read_bytes()).digest()
  print(file.suffix,'PASS')
call(factory,2)
assert dll.DllCanUnloadNow()==0
