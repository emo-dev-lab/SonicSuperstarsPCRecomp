/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0, see LICENSE.txt and NOTICE.txt.
   Forks and derived works have to keep the credit to SwitchRecomp by MZ Labs and the startup screen. */
#include <stdio.h>
#include <windows.h>
#include "../runtime/cpu.h"

enum { NTHREADS = 4, ITERATIONS = 100000 };
static u64 pair[2] __attribute__((aligned(16)));
static HANDLE start_event;

static DWORD WINAPI increment(void* unused){
  (void)unused;
  if(WaitForSingleObject(start_event, INFINITE)!=WAIT_OBJECT_0) return 1;
  for(int i=0;i<ITERATIONS;i++){
    u64 old;
    do { old=__atomic_load_n(&pair[1],__ATOMIC_SEQ_CST); }
    while(!swr_cas128(pair,0,old,0,old+1));
  }
  return 0;
}

int main(void){
  pair[0]=4; pair[1]=7;
  if(swr_cas128(pair,4,8,9,10) || pair[0]!=4 || pair[1]!=7) return 1;
  if(!swr_cas128(pair,4,7,9,10) || pair[0]!=9 || pair[1]!=10) return 1;

  pair[0]=pair[1]=0;
  start_event=CreateEventA(NULL,TRUE,FALSE,NULL);
  if(!start_event){ fprintf(stderr,"CreateEvent failed\n"); return 1; }
  HANDLE threads[NTHREADS];
  for(int i=0;i<NTHREADS;i++){
    threads[i]=CreateThread(NULL,0,increment,NULL,0,NULL);
    if(!threads[i]){ fprintf(stderr,"CreateThread failed\n"); return 1; }
  }
  if(!SetEvent(start_event) || WaitForMultipleObjects(NTHREADS,threads,TRUE,INFINITE)!=WAIT_OBJECT_0){
    fprintf(stderr,"Thread synchronization failed\n"); return 1;
  }
  for(int i=0;i<NTHREADS;i++){
    DWORD code;
    if(!GetExitCodeThread(threads[i],&code) || code){ fprintf(stderr,"Worker failed\n"); return 1; }
    CloseHandle(threads[i]);
  }
  CloseHandle(start_event);
  if(pair[0]!=0 || pair[1]!=(u64)NTHREADS*ITERATIONS){
    fprintf(stderr,"Lost updates: %llu of %d\n",(unsigned long long)pair[1],NTHREADS*ITERATIONS);
    return 1;
  }
  puts("128-bit atomic test passed");
  return 0;
}
