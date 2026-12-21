// x64 Explorer thumbnail provider, hosted through the standard stream interface.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winioctl.h>
#include <shlobj.h>
#include <thumbcache.h>
#include <new>
#include <string>
#include <vector>
#include <algorithm>
#include <wrl/client.h>
using Microsoft::WRL::ComPtr;
static HMODULE module;
static LONG live=0;
static const CLSID cls={0x8c313344,0x71ed,0x405e,{0x93,0x37,0x74,0x7b,0x07,0x19,0xe8,0xb6}};
struct Handle {
    HANDLE h=INVALID_HANDLE_VALUE;
    Handle()=default;
    Handle(const Handle&)=delete;
    ~Handle(){if(h && h!=INVALID_HANDLE_VALUE) CloseHandle(h);}
    bool scratch(){
        GUID id; wchar_t name[48],dir[MAX_PATH+1];
        if(FAILED(CoCreateGuid(&id))||!StringFromGUID2(id,name,48))return false;
        DWORD n=GetTempPathW(MAX_PATH,dir);
        auto create=[&](std::wstring path){
            h=CreateFileW((path+L"\\"+name).c_str(),GENERIC_READ|GENERIC_WRITE,0,nullptr,
                CREATE_NEW,FILE_ATTRIBUTE_TEMPORARY|FILE_FLAG_DELETE_ON_CLOSE,nullptr);
            return h!=INVALID_HANDLE_VALUE;
        };
        if(n && n<MAX_PATH && create(dir))return true;
        PWSTR low=nullptr;
        if(FAILED(SHGetKnownFolderPath(FOLDERID_LocalAppDataLow,0,nullptr,&low)))return false;
        bool ok=create(low);CoTaskMemFree(low);return ok;
    }
};
static bool seek(HANDLE h,LONGLONG pos){
    LARGE_INTEGER off;off.QuadPart=pos;
    return SetFilePointerEx(h,off,nullptr,FILE_BEGIN)!=0;
}
static bool stage(IStream* stream,HANDLE file){
    STATSTG stat{};
    if(FAILED(stream->Stat(&stat,STATFLAG_NONAME))||!stat.cbSize.QuadPart)return false;
    auto size=stat.cbSize.QuadPart;
    if(size>(1ULL<<40))return false;
    const ULONGLONG budget=8ULL<<20;
    std::vector<BYTE> buf(131072);
    auto copy=[&](ULONGLONG start,ULONGLONG length){
        LARGE_INTEGER off; off.QuadPart=start;
        if(FAILED(stream->Seek(off,STREAM_SEEK_SET,nullptr))||!seek(file,start))return false;
        while(length){
            ULONG got=0;DWORD written=0;
            if(FAILED(stream->Read(buf.data(),(ULONG)(std::min)(length,(ULONGLONG)buf.size()),&got))||!got||
               !WriteFile(file,buf.data(),got,&written,nullptr)||got!=written)return false;
            length-=got;
        }
        return true;
    };
    if(!copy(0,(std::min)(size,budget)))return false;
    // Keep absolute offsets for the F4V index, without copying gigabytes.
    if(size>budget){
        BYTE header[12];DWORD n;
        if(!seek(file,0)||!ReadFile(file,header,12,&n,nullptr)||n!=12)return false;
        if(!memcmp(header+4,"ftyp",4)){
            if(size>2*budget && !DeviceIoControl(file,FSCTL_SET_SPARSE,nullptr,0,nullptr,0,&n,nullptr))return false;
            auto tail=(std::min)(size-budget,budget);
            if(!copy(size-tail,tail))return false;
        }
    }
    return seek(file,0);
}

struct Attributes {
    LPPROC_THREAD_ATTRIBUTE_LIST list=nullptr;
    ~Attributes(){if(list)DeleteProcThreadAttributeList(list);}
};
static HRESULT render(IStream* stream,UINT cx,HBITMAP* out,WTS_ALPHATYPE* alpha){
    if(!cx||!stream)return E_INVALIDARG;
    UINT side=(std::min)(cx,512U);
    wchar_t path[32768];
    DWORD len=GetModuleFileNameW(module,path,32768);
    if(!len||len>=32768)return E_FAIL;
    std::wstring dir(path);dir.resize(dir.find_last_of(L'\\'));
    std::wstring exe=dir+L"\\ffmpeg.exe",s=std::to_wstring(side);
    std::wstring cmd=L"\""+exe+L"\" -hide_banner -loglevel error -nostdin -threads 1 -filter_threads 1 "
        L"-protocol_whitelist fd -format_whitelist mov,mxf,rm -probesize 4194304 -analyzeduration 1500000 "
        L"-i fd: -map 0:V:0 -an -sn -dn -frames:v 1 -vf scale="+s+L":"+s+
        L":force_original_aspect_ratio=decrease,pad="+s+L":"+s+L":(ow-iw)/2:(oh-ih)/2 "
        L"-pix_fmt bgra -threads 1 -f rawvideo pipe:1";
    Handle in,output,err;
    if(!in.scratch()||!stage(stream,in.h)||!output.scratch())return E_FAIL;
    err.h=CreateFileW(L"NUL",GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE,nullptr,OPEN_EXISTING,0,nullptr);
    HANDLE handles[]={in.h,output.h,err.h};
    for(auto h:handles)if(!SetHandleInformation(h,HANDLE_FLAG_INHERIT,HANDLE_FLAG_INHERIT))return E_FAIL;
    SIZE_T bytes=0;
    InitializeProcThreadAttributeList(nullptr,1,0,&bytes);
    std::vector<BYTE> storage(bytes);
    Attributes attrs;
    auto list=reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(storage.data());
    if(!InitializeProcThreadAttributeList(list,1,0,&bytes))return E_FAIL;
    attrs.list=list;
    if(!UpdateProcThreadAttribute(list,0,PROC_THREAD_ATTRIBUTE_HANDLE_LIST,handles,sizeof(handles),nullptr,nullptr))return E_FAIL;
    STARTUPINFOEXW si{};si.StartupInfo.cb=sizeof(si);si.lpAttributeList=list;
    si.StartupInfo.dwFlags=STARTF_USESTDHANDLES;
    si.StartupInfo.hStdInput=in.h;si.StartupInfo.hStdOutput=output.h;si.StartupInfo.hStdError=err.h;
    PROCESS_INFORMATION pi{};
    if(!CreateProcessW(exe.c_str(),cmd.data(),nullptr,nullptr,TRUE,
        EXTENDED_STARTUPINFO_PRESENT|CREATE_NO_WINDOW|BELOW_NORMAL_PRIORITY_CLASS,
        nullptr,dir.c_str(),&si.StartupInfo,&pi))return HRESULT_FROM_WIN32(GetLastError());
    CloseHandle(pi.hThread);
    Handle proc;proc.h=pi.hProcess;
    if(WaitForSingleObject(proc.h,7000)!=WAIT_OBJECT_0){TerminateProcess(proc.h,1);return E_FAIL;}
    DWORD code;
    if(!GetExitCodeProcess(proc.h,&code)||code||!seek(output.h,0))return E_FAIL;
    BITMAPINFO info{};auto& b=info.bmiHeader;b.biSize=sizeof(b);b.biWidth=side;b.biHeight=-(LONG)side;
    b.biPlanes=1;b.biBitCount=32;b.biCompression=BI_RGB;
    void* bits=nullptr;
    HBITMAP image=CreateDIBSection(nullptr,&info,DIB_RGB_COLORS,&bits,nullptr,0);
    if(!image)return E_FAIL;
    DWORD got=0,count=side*side*4;
    if(!ReadFile(output.h,bits,count,&got,nullptr)||got!=count){DeleteObject(image);return E_FAIL;}
    *out=image;*alpha=WTSAT_RGB;return S_OK;
}

class Provider final:public IInitializeWithStream,public IThumbnailProvider {
    LONG refs=1;
    ComPtr<IStream> stream;
public:
    Provider(){InterlockedIncrement(&live);}
    ~Provider(){InterlockedDecrement(&live);}
    ULONG STDMETHODCALLTYPE AddRef() override{return InterlockedIncrement(&refs);}
    ULONG STDMETHODCALLTYPE Release() override{auto n=InterlockedDecrement(&refs);if(!n)delete this;return n;}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id,void** pp) override{
        if(!pp)return E_POINTER;
        *pp=nullptr;
        if(id==IID_IUnknown||id==__uuidof(IInitializeWithStream))*pp=static_cast<IInitializeWithStream*>(this);
        else if(id==__uuidof(IThumbnailProvider))*pp=static_cast<IThumbnailProvider*>(this);
        else return E_NOINTERFACE;
        AddRef();return S_OK;
    }
    HRESULT STDMETHODCALLTYPE Initialize(IStream* input,DWORD) override{
        if(!input||stream)return E_INVALIDARG;
        stream=input;return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetThumbnail(UINT cx,HBITMAP* out,WTS_ALPHATYPE* alpha) override{
        if(!out||!alpha)return E_POINTER;
        *out=nullptr;
        try{return render(stream.Get(),cx,out,alpha);}catch(...){return E_FAIL;}
    }
};
class Factory final:public IClassFactory {
    LONG refs=1;
public:
    Factory(){InterlockedIncrement(&live);}
    ~Factory(){InterlockedDecrement(&live);}
    ULONG STDMETHODCALLTYPE AddRef() override{return InterlockedIncrement(&refs);}
    ULONG STDMETHODCALLTYPE Release() override{auto n=InterlockedDecrement(&refs);if(!n)delete this;return n;}
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id,void** pp) override{
        if(!pp)return E_POINTER;
        *pp=nullptr;
        if(id!=IID_IUnknown&&id!=IID_IClassFactory)return E_NOINTERFACE;
        *pp=static_cast<IClassFactory*>(this);AddRef();return S_OK;
    }
    HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown* outer,REFIID id,void** pp) override{
        if(outer)return CLASS_E_NOAGGREGATION;
        auto obj=new(std::nothrow)Provider;
        if(!obj)return E_OUTOFMEMORY;
        auto hr=obj->QueryInterface(id,pp);obj->Release();return hr;
    }
    HRESULT STDMETHODCALLTYPE LockServer(BOOL lock) override{
        if(lock)InterlockedIncrement(&live);else InterlockedDecrement(&live);return S_OK;
    }
};
extern "C" HRESULT WINAPI DllGetClassObject(REFCLSID c,REFIID id,void** pp){
    if(c!=cls)return CLASS_E_CLASSNOTAVAILABLE;
    auto f=new(std::nothrow)Factory;
    if(!f)return E_OUTOFMEMORY;
    auto hr=f->QueryInterface(id,pp);f->Release();return hr;
}
extern "C" HRESULT WINAPI DllCanUnloadNow(){return live?S_FALSE:S_OK;}
BOOL WINAPI DllMain(HINSTANCE dll,DWORD reason,LPVOID){
    if(reason==DLL_PROCESS_ATTACH)module=dll;
    return TRUE;
}
