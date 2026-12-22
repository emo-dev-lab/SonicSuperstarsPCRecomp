/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0, see LICENSE.txt and NOTICE.txt.
   Forks and derived works have to keep the credit to SwitchRecomp by MZ Labs and the startup screen. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../runtime/kernel.c"

u8* g_mem;
static int calls, entries, results, tail_call;

void logf_(int level, const char* fmt, ...){
  (void)level;
  if(strstr(fmt,"nvrm: %s(")) entries++;
  if(strstr(fmt,"nvrm: %s ->")) results++;
}

void mem_query(u64 addr, MemBlock* out){
  (void)addr;
  memset(out,0,sizeof(*out));
  out->state=MS_FREE;
}

static void guest_fn(CPU* c, u64 entry){
  (void)entry;
  calls++;
  c->x[0]=42;
  c->pc=tail_call? c->x[30]+4 : c->x[30];
}

int main(void){
  CPU c={0};
  c.x[30]=0x100;
  g_nt[0].a=0x200;
  g_nt[0].f=guest_fn;
  g_nt[0].nm="NvRmGpuDeviceChooseKind";
  g_nnt=1;
  int cap=nvrm_cap(g_nt[0].nm);
  for(int i=0;i<cap+20;i++){
    hle_nvrm_trace(&c,0x200);
    assert(c.x[0]==42 && c.pc==c.x[30]);
  }
  assert(calls==cap+20 && entries==cap && results==cap);

  calls=entries=results=0;
  g_nt[0].n=0;
  tail_call=1;
  for(int i=0;i<cap+2;i++) hle_nvrm_trace(&c,0x200);
  assert(calls==cap+2 && entries==cap && results==0);
  puts("PASS: NV resource manager trace limit");
  return 0;
}
