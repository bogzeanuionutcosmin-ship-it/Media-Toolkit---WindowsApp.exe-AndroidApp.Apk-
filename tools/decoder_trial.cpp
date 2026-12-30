#include <windows.h>
#include <dshow.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <wrl/client.h>
#include <cstdio>
using Microsoft::WRL::ComPtr;
#define OK(call) do { HRESULT hr=(call); if(FAILED(hr)){printf("%d %lx\n",__LINE__,hr);return 1;} }while(0)

int wmain(int argc,wchar_t**argv){
 if(argc<3)return 2;
 OK(CoInitializeEx(nullptr,COINIT_MULTITHREADED));
 if(argv[1][0]=='m'){
  OK(MFStartup(MF_VERSION));
  ComPtr<IMFSourceReader> r;
  OK(MFCreateSourceReaderFromURL(argv[2],nullptr,&r));
  ComPtr<IMFMediaType> typ;
  OK(MFCreateMediaType(&typ));
  OK(typ->SetGUID(MF_MT_MAJOR_TYPE,MFMediaType_Video));
  OK(typ->SetGUID(MF_MT_SUBTYPE,MFVideoFormat_NV12));
  DWORD s=MF_SOURCE_READER_FIRST_VIDEO_STREAM;
  OK(r->SetCurrentMediaType(s,nullptr,typ.Get()));
  int n=0;
  for(;;){
   DWORD flags=0;
   ComPtr<IMFSample> frame;
   OK(r->ReadSample(s,0,nullptr,&flags,nullptr,&frame));
   if(flags&MF_SOURCE_READERF_ENDOFSTREAM)break;
   if(frame)n++;
  }
  printf("MF frames %d\n",n);
  return n?0:1;
 }
 ComPtr<IGraphBuilder> graph;
 OK(CoCreateInstance(CLSID_FilterGraph,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&graph)));
 ComPtr<IBaseFilter> src,decoder,sink;
 CLSID lav,nullRenderer;
 OK(CLSIDFromString(L"{C1F400A4-3F08-11D3-9F0B-006008039E37}",&nullRenderer));
 OK(CLSIDFromString(L"{EE30215D-164F-4A92-A4EB-9D4C13390F9F}",&lav));
 OK(CoCreateInstance(lav,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&decoder)));
 OK(graph->AddFilter(decoder.Get(),L"LAV Video"));
 OK(graph->AddSourceFilter(argv[2],L"Source",&src));
 OK(CoCreateInstance(nullRenderer,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&sink)));
 OK(graph->AddFilter(sink.Get(),L"Sink"));
 ComPtr<ICaptureGraphBuilder2> builder;
 OK(CoCreateInstance(CLSID_CaptureGraphBuilder2,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&builder)));
 OK(builder->SetFiltergraph(graph.Get()));
 OK(builder->RenderStream(nullptr,&MEDIATYPE_Video,src.Get(),decoder.Get(),sink.Get()));
 ComPtr<IMediaFilter> filter;
 OK(graph.As(&filter));
 OK(filter->SetSyncSource(nullptr));
 ComPtr<IMediaControl> control;
 OK(graph.As(&control));
 ComPtr<IMediaEvent> event;
 OK(graph.As(&event));
 OK(control->Run());
 long code=0;
 OK(event->WaitForCompletion(30000,&code));
 control->Stop();
 printf("LAV result %ld\n",code);
 return code==EC_COMPLETE?0:1;
}
