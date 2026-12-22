/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0, see LICENSE.txt and NOTICE.txt.
   Forks and derived works have to keep the credit to SwitchRecomp by MZ Labs and the startup screen. */
#include <assert.h>
#include <stdio.h>
#include "../runtime/shader.c"

u32 g_loop_limit=16384, g_sm86_rets[64], g_sm86_nrets, g_sm86_nnmap;
u32 g_sm86_brxb_base[64], g_sm86_brxb_idx[64], g_sm86_nbrxb, *g_sm86_nmap;
int g_texoff_emul;

static u64 mov_c(u32 dst, u32 bank, u32 offset){
  return (0x4c98ull<<48) | ((u64)bank<<34) | ((u64)(offset/4)<<20) | dst;
}

static u64 lop_c(u32 dst, u32 src, u32 bank, u32 offset, u32 op){
  return (0x4c40ull<<48) | ((u64)op<<41) | ((u64)bank<<34) | ((u64)(offset/4)<<20) | ((u64)src<<8) | dst;
}

int main(void){
  u64 code[16]={0}; Ctx c={0}; u32 bank, off;
  c.w=code; c.nwords=16; ops_init();

  assert(!strcmp(RF(&c,254),"uintBitsToFloat(r254)"));
  assert(c.used_reg[254]);
  assert(!strcmp(RF(&c,255),"0.0"));
  assert(!strcmp(RF(&c,256),"0.0"));
  assert(!strcmp(RF(&c,257),"0.0"));

  code[11]=mov_c(1,2,0x180);
  code[12]=lop_c(1,1,2,0x580,1);
  assert(track_handle(&c,13,1,&bank,&off));
  assert(bank==2 && off==0x180 && g_bl2 && g_bl2_bank==2 && g_bl2_off==0x580/4);

  code[12]=lop_c(1,255,3,0x240,1);
  assert(track_handle(&c,13,1,&bank,&off));
  assert(bank==3 && off==0x240 && !g_bl2);

  code[12]=lop_c(1,1,2,0x580,0);
  assert(track_handle(&c,13,1,&bank,&off));
  assert(bank==2 && off==0x180 && !g_bl2);

  code[12]=lop_c(1,1,2,0x580,1);
  code[13]=lop_c(1,1,4,0x200,1);
  assert(!track_handle(&c,15,1,&bank,&off));

  puts("PASS: shader texture handles");
  return 0;
}
